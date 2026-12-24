"""Fixed remaining upstream packages match their local source distributions."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import pprint
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('workflow_kit_sources_tests', ROOT / 'scripts/workflow-kit-sources.py')
sources = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sources)


def select_test_pins(workspace, *tools):
    path = workspace / 'scripts/build-workflow-kit.py'
    text = path.read_text(encoding='utf-8')
    assignment = sources.pin_assignment(ast.parse(text))
    pins = tuple(pin for pin in ast.literal_eval(assignment.value) if pin['id'] in tools)
    lines = text.splitlines(keepends=True)
    lines[assignment.lineno - 1:assignment.end_lineno] = ['PINNED_SOURCES = ' + pprint.pformat(pins) + '\n']
    path.write_text(''.join(lines), encoding='utf-8')


class SourceSummaryTests(unittest.TestCase):
    def test_workspace_snapshot_propagates_directory_read_errors(self):
        with tempfile.TemporaryDirectory(prefix='kit-scan-error-') as temporary:
            root = Path(temporary)
            (root / 'resources/workflow-kit').mkdir(parents=True)
            with mock.patch.object(sources.os, 'scandir', side_effect=PermissionError('unreadable overlay')):
                with self.assertRaisesRegex(PermissionError, 'unreadable overlay'):
                    sources.workspace_files(root)

    @unittest.skipUnless(os.name == 'nt', 'Windows extended paths are platform-specific')
    def test_long_overlay_file_is_snapshotted_and_applied(self):
        with tempfile.TemporaryDirectory(prefix='kit-longpath-') as temporary:
            container = Path(temporary).resolve()
            root = container / ('r' * 90)
            root.mkdir()
            extended = Path('\\\\?\\' + str(root))
            overlay = extended / 'resources/workflow-kit/overlays/probe'
            path = overlay / ('a' * 45) / (('b' * 60) + '.mjs')
            try:
                path.parent.mkdir(parents=True)
                path.write_bytes(b'long path overlay\n')
                self.assertGreater(len(str(path)) - 4, 260)
                relative = 'resources/workflow-kit/overlays/probe/' + ('a' * 45) + '/' + (('b' * 60) + '.mjs')
                self.assertEqual(sources.workspace_files(root)[relative], sources.digest(b'long path overlay\n'))
                spec = importlib.util.spec_from_file_location('longpath_kit_builder', ROOT / 'scripts/build-workflow-kit.py')
                builder = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(builder)
                files = {}
                builder.apply_overlay(files, 'probe', root / 'resources/workflow-kit/overlays/probe')
                self.assertEqual(files['payload/' + ('a' * 45) + '/' + (('b' * 60) + '.mjs')], b'long path overlay\n')
            finally:
                # The exact fresh child of the test fixture is the only recursive target.
                self.assertTrue(root.resolve().is_relative_to(container))
                shutil.rmtree(extended)

    def test_snapshot_rejects_missing_extra_and_changed_kit_files(self):
        baseline = json.loads(sources.SNAPSHOTS.read_text(encoding='utf-8'))
        runner = 'resources/workflow-kit/common/run.py'
        for label in ('missing', 'extra', 'changed'):
            with self.subTest(label=label):
                files = dict(baseline['workspaceFiles'])
                if label == 'missing':
                    del files[runner]
                elif label == 'extra':
                    files['resources/workflow-kit/not-packaged.md'] = '0' * 64
                else:
                    files[runner] = '0' * 64
                candidate = dict(baseline, workspaceFiles=files)
                with mock.patch.object(sources, 'SNAPSHOTS') as snapshot:
                    snapshot.read_text.return_value = json.dumps(candidate)
                    with self.assertRaisesRegex(ValueError, 'Workspace overlay or profile'):
                        sources.check()

    def test_codebase_wiki_archive_root_tracks_the_upstream_version(self):
        self.assertEqual(
            'codebase-llm-wiki-codex-0.7.0',
            sources.archive_root('codebase-wiki', '0.7.0', {'root': 'codebase-llm-wiki-codex-0.6.4'}),
        )

    def test_vendor_bytes_keep_release_line_endings(self):
        data = b'line one\r\nline two\n'
        self.assertEqual(data, sources.normalize_source_text(
            'codebase-wiki', '.agents/skills/codebase-wiki/vendor/archify/SKILL.md', data,
        ))
        self.assertEqual(data, sources.normalize_source_text(
            'codebase-wiki', '.agents/skills/codebase-wiki/vendor/archify-manifest.json', data,
        ))
        self.assertEqual(b'line one\nline two\n', sources.normalize_source_text(
            'codebase-wiki', '.agents/skills/codebase-wiki/references/intent-routing.md', data,
        ))

    def test_source_notes_follow_each_new_pin_instead_of_a_historical_version(self):
        spec = importlib.util.spec_from_file_location('workflow_kit_summary_test', ROOT / 'scripts/build-workflow-kit.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        versions = {'codebase-wiki': '91.2.3',
                    'merge-reviewer': '93.4.5', 'release-reviewer': '94.5.6', 'security-reviewer': '95.6.7',
                    'bmad-method': '96.7.8'}
        pinned = {tool: {'version': version} for tool, version in versions.items()}
        pinned['release-reviewer'].update({
            'minimumVersion': versions['release-reviewer'],
            'payloadSha256': 'a' * 64,
        })
        notes = builder.source_summary(pinned)
        self.assertEqual(6, len(notes))
        self.assertEqual(
            f"ReleaseReviewer minimum version {versions['release-reviewer']} with payload SHA-256 {'a' * 64}.",
            notes[0],
        )
        for note, tool, label in zip(notes[1:], versions, ('Codebase LLM Wiki', 'MergeReviewer', 'ReleaseReviewer', 'SecurityReviewer', 'BMAD Method')):
            prefix = f'Official {label} {versions[tool]} ' if tool == 'bmad-method' else f'Native {label} {versions[tool]} '
            self.assertTrue(note.startswith(prefix), note)


class SourcePackageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='kit-upstream-source-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.workspace = self.base / 'GitlabWorkSpace'
        self.reviewer = self.base / 'selected-source'
        (self.workspace / 'scripts').mkdir(parents=True)
        shutil.copyfile(ROOT / 'scripts/build-workflow-kit.py', self.workspace / 'scripts/build-workflow-kit.py')
        shutil.copyfile(ROOT / 'VERSION', self.workspace / 'VERSION')
        snapshot = json.loads((ROOT / 'resources/offline-tools/source-snapshots.json').read_text(encoding='utf-8'))
        snapshot['sources'] = {'merge-reviewer': snapshot['sources']['merge-reviewer']}
        snapshot['workspaceFiles'] = {}
        directory = self.workspace / 'resources/offline-tools'
        (directory / 'sources').mkdir(parents=True)
        self.snapshot = directory / 'source-snapshots.json'
        self.snapshot.write_text(json.dumps(snapshot), encoding='utf-8')
        archive = snapshot['sources']['merge-reviewer']['filename']
        shutil.copyfile(ROOT / 'resources/offline-tools/sources' / archive, directory / 'sources' / archive)
        with zipfile.ZipFile(directory / 'sources' / archive) as stream:
            for item in stream.infolist():
                if item.is_dir():
                    continue
                name = Path(item.filename)
                self.assertEqual(name.parts[0], 'merge-reviewer')
                target = self.reviewer / 'skills' / name
                self.assertTrue(target.resolve().is_relative_to(self.reviewer))
                data = stream.read(item)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(sources, 'ROOT', self.workspace).start()
        mock.patch.object(sources, 'SNAPSHOTS', self.snapshot).start()
        mock.patch.object(sources, 'REPOS', {'merge-reviewer': 'MergeReviewer'}).start()
        select_test_pins(self.workspace, 'merge-reviewer')

    def test_default_uses_fixed_archives_and_freeze_requires_a_path(self):
        archive = self.workspace / 'scripts/build-workflow-kit.py'
        before = self.snapshot.read_bytes(), archive.read_bytes()
        with mock.patch.object(sources, 'local_entries', side_effect=AssertionError('Read local source')):
            self.assertFalse(sources.check()['localCompared'])
            with self.assertRaisesRegex(ValueError, '--source-repo'):
                sources.freeze(['merge-reviewer'])
        self.assertEqual(before, (self.snapshot.read_bytes(), archive.read_bytes()))

    def test_complete_reviewer_package_matches_local_distribution(self):
        result = sources.check({'merge-reviewer': self.reviewer})
        self.assertTrue(result['ok'])
        record = json.loads(self.snapshot.read_text(encoding='utf-8'))['sources']['merge-reviewer']
        self.assertTrue({'SKILL.md', 'VERSION'} <= set(record['files']))
        self.assertIn('scripts/review_workspace.py', record['files'])

    def test_package_document_and_version_drift_are_rejected(self):
        for name in ('SKILL.md', 'VERSION'):
            with self.subTest(name=name):
                path = self.reviewer / 'skills/merge-reviewer' / name
                original = path.read_bytes()
                try:
                    path.write_bytes(original + b'changed\n')
                    with self.assertRaisesRegex(ValueError, 'local source drift'):
                        sources.check({'merge-reviewer': self.reviewer})
                finally:
                    path.write_bytes(original)

    def test_windows_text_line_endings_match_without_changing_archive_identity(self):
        before = self.snapshot.read_bytes()
        directory = self.reviewer / 'skills/merge-reviewer'
        for path in directory.rglob('*'):
            if path.is_file() and (path.suffix.lower() in ('.md', '.py', '.yaml', '.yml', '.json', '.txt', '.toml') or path.name == 'VERSION'):
                path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        self.assertTrue(sources.check({'merge-reviewer': self.reviewer})['ok'])
        self.assertEqual(before, self.snapshot.read_bytes())

    def test_binary_source_bytes_are_not_normalized(self):
        target = self.reviewer / 'skills/merge-reviewer/payload.bin'
        target.write_bytes(b'a\r\nb')
        _, entries = sources.local_entries('merge-reviewer', self.reviewer)
        self.assertEqual(b'a\r\nb', entries['payload.bin'])
        with self.assertRaisesRegex(ValueError, 'local source drift'):
            sources.check({'merge-reviewer': self.reviewer})

    def test_scoped_freeze_preserves_unselected_source_without_reading_its_live_checkout(self):
        shutil.copyfile(ROOT / 'scripts/build-workflow-kit.py', self.workspace / 'scripts/build-workflow-kit.py')
        select_test_pins(self.workspace, 'merge-reviewer', 'release-reviewer')
        snapshot = json.loads(self.snapshot.read_text(encoding='utf-8'))
        release = json.loads((ROOT / 'resources/offline-tools/source-snapshots.json').read_text(encoding='utf-8'))['sources']['release-reviewer']
        snapshot['sources']['release-reviewer'] = release
        self.snapshot.write_text(json.dumps(snapshot), encoding='utf-8')
        archive = self.workspace / 'resources/offline-tools/sources' / release['filename']
        shutil.copyfile(ROOT / 'resources/offline-tools/sources' / release['filename'], archive)
        before = archive.read_bytes()
        read = sources.local_entries
        with mock.patch.object(sources, 'REPOS', {'merge-reviewer': 'MergeReviewer', 'release-reviewer': 'ReleaseReviewer'}), \
             mock.patch.object(sources, 'git_info', return_value={'commit': 'a' * 40, 'dirty': False}), \
             mock.patch.object(sources, 'local_entries', side_effect=lambda tool, repo: read(tool, repo) if tool == 'merge-reviewer' else self.fail('Read unselected source')):
            result = sources.freeze(['merge-reviewer'], source_repos={'merge-reviewer': self.reviewer})
        self.assertTrue(result['ok'])
        self.assertFalse(result['localCompared'])
        self.assertEqual(release, json.loads(self.snapshot.read_text(encoding='utf-8'))['sources']['release-reviewer'])
        self.assertEqual(before, archive.read_bytes())

    def test_candidate_freeze_uses_only_git_bytes_and_keeps_existing_archive(self):
        def git(*args):
            return subprocess.check_output(['git', '-C', str(self.reviewer), *args], text=True).strip()

        baseline = json.loads(self.snapshot.read_text(encoding='utf-8'))['sources']['merge-reviewer']
        original = self.snapshot.parent / 'sources' / baseline['filename']
        original_bytes = original.read_bytes()
        skill = self.reviewer / 'skills/merge-reviewer/SKILL.md'
        approved = skill.read_bytes() + b'\nApproved candidate.\n'
        skill.write_bytes(approved)
        git('init', '--quiet')
        git('config', 'core.autocrlf', 'false')
        git('add', 'skills')
        git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
            'commit', '--quiet', '--no-gpg-sign', '-m', 'Freeze candidate')
        commit = git('rev-parse', 'HEAD')
        skill.write_bytes(b'Uncommitted change.\n')
        (skill.parent / 'untracked.txt').write_bytes(b'Untracked bytes')
        with self.assertRaisesRegex(ValueError, 'is frozen|existing source archive conflicts'):
            sources.freeze(['merge-reviewer'], source_repos={'merge-reviewer': self.reviewer})
        with self.assertRaises(subprocess.CalledProcessError):
            sources.freeze(candidates={'merge-reviewer': '0' * 40}, source_repos={'merge-reviewer': self.reviewer})
        sources.freeze(candidates={'merge-reviewer': commit}, source_repos={'merge-reviewer': self.reviewer})
        frozen = json.loads(self.snapshot.read_text(encoding='utf-8'))['sources']['merge-reviewer']
        self.assertEqual('local-candidate', frozen['sourceKind'])
        self.assertEqual(commit, frozen['commit'])
        self.assertFalse(frozen['dirty'])
        self.assertIn(commit[:12], frozen['filename'])
        self.assertEqual(approved, sources.archive_entries(frozen)['SKILL.md'])
        self.assertNotIn('untracked.txt', sources.archive_entries(frozen))
        self.assertEqual(original_bytes, original.read_bytes())
        recorded_snapshot = self.snapshot.read_bytes()
        with self.assertRaisesRegex(ValueError, 'is frozen'):
            sources.freeze(['merge-reviewer'], source_repos={'merge-reviewer': self.reviewer})
        version = skill.with_name('VERSION')
        previous_version = version.read_bytes()
        version.write_bytes(b'90.1.0\n')
        with self.assertRaisesRegex(ValueError, 'is frozen'):
            sources.freeze(['merge-reviewer'], source_repos={'merge-reviewer': self.reviewer})
        self.assertEqual(recorded_snapshot, self.snapshot.read_bytes())
        version.write_bytes(previous_version)
        skill.write_bytes(approved)
        (skill.parent / 'untracked.txt').unlink()
        sources.freeze(['merge-reviewer'], source_repos={'merge-reviewer': self.reviewer})
        self.assertEqual(recorded_snapshot, self.snapshot.read_bytes())

    def test_local_freeze_keeps_an_older_formal_archive_with_different_bytes(self):
        state = json.loads(self.snapshot.read_bytes())
        current = state['sources']['merge-reviewer']
        current['sourceKind'] = 'official-release'
        self.snapshot.write_text(json.dumps(state), encoding='utf-8')
        prior = self.snapshot.parent / 'sources/merge-reviewer-0.0.1.zip'
        with zipfile.ZipFile(prior, 'w') as archive:
            archive.writestr('merge-reviewer/VERSION', '0.0.1\n')
            archive.writestr('merge-reviewer/SKILL.md', 'Formal fixture\n')
        expected = prior.read_bytes(), self.snapshot.read_bytes()
        (self.reviewer / 'skills/merge-reviewer/VERSION').write_text('0.0.1\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'existing source archive conflicts'):
            sources.freeze(['merge-reviewer'], source_repos={'merge-reviewer': self.reviewer})
        self.assertEqual(expected, (prior.read_bytes(), self.snapshot.read_bytes()))


class ReleaseFreezeRegressionTests(unittest.TestCase):
    def test_scoped_release_freeze_refreshes_compatibility_payload_identity(self):
        with tempfile.TemporaryDirectory(prefix='kit-release-style-freeze-') as temporary:
            workspace = Path(temporary).resolve()
            (workspace / 'scripts').mkdir()
            (workspace / 'resources/offline-tools/sources').mkdir(parents=True)
            (workspace / 'resources/workflow-kit').mkdir()
            shutil.copyfile(ROOT / 'scripts/build-workflow-kit.py', workspace / 'scripts/build-workflow-kit.py')
            shutil.copyfile(ROOT / 'VERSION', workspace / 'VERSION')
            select_test_pins(workspace, 'release-reviewer')
            original_builder = sources.load_module('original_release_style_pin', workspace / 'scripts/build-workflow-kit.py')
            original_minimum = next(item for item in original_builder.PINNED_SOURCES
                                    if item['id'] == 'release-reviewer')['minimum_version']
            snapshots = workspace / 'resources/offline-tools/source-snapshots.json'
            snapshots.write_text(json.dumps({'schema': 'GitLabWorkspaceSourceSnapshots/v1',
                                             'sources': {}, 'workspaceFiles': {}}), encoding='utf-8')
            entries = {'VERSION': b'0.12.1\n', 'SKILL.md': b'# Release\n',
                       'references/report-style.md': b'Explicit user selection only.\n'}
            with mock.patch.multiple(sources, ROOT=workspace, SNAPSHOTS=snapshots), \
                 mock.patch.object(sources, 'REPOS', {'release-reviewer': 'ReleaseReviewer'}), \
                 mock.patch.object(sources, 'local_entries', return_value=('0.12.1', entries)), \
                 mock.patch.object(sources, 'git_info', return_value={'commit': 'a' * 40, 'dirty': True}):
                self.assertTrue(sources.freeze(['release-reviewer'], source_repos={'release-reviewer': workspace})['ok'])
            frozen = json.loads(snapshots.read_text(encoding='utf-8'))['sources']['release-reviewer']
            rebuilt = sources.load_module('refreshed_release_style_pin', workspace / 'scripts/build-workflow-kit.py')
            pin = next(item for item in rebuilt.PINNED_SOURCES if item['id'] == 'release-reviewer')
            rows = [[name, sources.digest(data)] for name, data in sorted(entries.items())]
            expected = sources.digest(json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
            self.assertEqual(expected, frozen['payloadSha256'])
            self.assertEqual(expected, pin['payload_sha256'])
            self.assertTrue(frozen['dirty'])
            self.assertEqual(original_minimum, pin['minimum_version'])


class WikiFreezeRegressionTests(unittest.TestCase):
    def test_wiki_freeze_uses_new_root_is_stable_and_preserves_other_sources(self):
        with tempfile.TemporaryDirectory(prefix='kit-wiki-freeze-') as temporary:
            base = Path(temporary).resolve()
            workspace = base / 'GitlabWorkSpace'
            (workspace / 'scripts').mkdir(parents=True)
            (workspace / 'resources/offline-tools/sources').mkdir(parents=True)
            (workspace / 'resources/workflow-kit').mkdir(parents=True)
            shutil.copyfile(ROOT / 'scripts/build-workflow-kit.py', workspace / 'scripts/build-workflow-kit.py')
            shutil.copyfile(ROOT / 'VERSION', workspace / 'VERSION')
            select_test_pins(workspace, 'codebase-wiki', 'merge-reviewer')

            original = json.loads((ROOT / 'resources/offline-tools/source-snapshots.json').read_text(encoding='utf-8'))
            unselected_record = original['sources']['merge-reviewer']
            snapshots = workspace / 'resources/offline-tools/source-snapshots.json'
            snapshots.write_text(json.dumps({
                'schema': original['schema'],
                'sources': {'merge-reviewer': unselected_record},
                'workspaceFiles': {},
                'capabilities': original['capabilities'],
            }), encoding='utf-8')
            untouched_archive = workspace / 'resources/offline-tools/sources' / unselected_record['filename']
            shutil.copyfile(ROOT / 'resources/offline-tools/sources' / unselected_record['filename'], untouched_archive)
            untouched_before = untouched_archive.read_bytes()

            wiki_entries = {
                'VERSION': b'0.7.0\n',
                'SKILL.md': b'# Wiki 0.7.0\r\n',
                '.agents/skills/codebase-wiki/vendor/archify/SKILL.md': b'upstream\r\nbytes\n',
                '.agents/skills/codebase-wiki/vendor/archify-manifest.json': b'{"line":"one\\r\\ntwo"}\r\n',
            }
            mocker = mock.patch.multiple(
                sources,
                ROOT=workspace,
                SNAPSHOTS=snapshots,
            )
            mocker.start()
            self.addCleanup(mocker.stop)
            repos_patch = mock.patch.object(
                sources, 'REPOS', {'codebase-wiki': 'code-base-llm-wiki', 'merge-reviewer': 'MergeReviewer'}
            )
            repos_patch.start()
            self.addCleanup(repos_patch.stop)
            entries_patch = mock.patch.object(sources, 'local_entries', return_value=('0.7.0', wiki_entries))
            entries_patch.start()
            self.addCleanup(entries_patch.stop)
            git_patch = mock.patch.object(sources, 'git_info', return_value={
                'commit': 'ed2c1d709994abbf41044fa10ccbfcf441c735ba', 'dirty': False,
            })
            git_patch.start()
            self.addCleanup(git_patch.stop)

            first = sources.freeze(['codebase-wiki'], source_repos={'codebase-wiki': base / 'wiki-source'})
            self.assertTrue(first['ok'])
            record = json.loads(snapshots.read_text(encoding='utf-8'))['sources']['codebase-wiki']
            self.assertEqual('codebase-llm-wiki-codex-0.7.0', record['entryRoot'])
            self.assertEqual('ed2c1d709994abbf41044fa10ccbfcf441c735ba', record['commit'])
            self.assertFalse(record['dirty'])
            archive = workspace / 'resources/offline-tools/sources' / record['filename']
            frozen_bytes = archive.read_bytes()
            with zipfile.ZipFile(archive) as stream:
                names = [name for name in stream.namelist() if not name.endswith('/')]
                self.assertTrue(names)
                self.assertTrue(all(name.startswith('codebase-llm-wiki-codex-0.7.0/') for name in names))
                self.assertFalse(any('0.6.4' in name for name in names))
                self.assertEqual(
                    wiki_entries['.agents/skills/codebase-wiki/vendor/archify/SKILL.md'],
                    stream.read('codebase-llm-wiki-codex-0.7.0/.agents/skills/codebase-wiki/vendor/archify/SKILL.md'),
                )
                self.assertEqual(
                    wiki_entries['.agents/skills/codebase-wiki/vendor/archify-manifest.json'],
                    stream.read('codebase-llm-wiki-codex-0.7.0/.agents/skills/codebase-wiki/vendor/archify-manifest.json'),
                )
            first_snapshot = snapshots.read_bytes()

            second = sources.freeze(['codebase-wiki'], source_repos={'codebase-wiki': base / 'wiki-source'})
            self.assertTrue(second['ok'])
            self.assertEqual(frozen_bytes, archive.read_bytes())
            self.assertEqual(first_snapshot, snapshots.read_bytes())
            self.assertEqual(untouched_before, untouched_archive.read_bytes())
            self.assertEqual(unselected_record,
                             json.loads(snapshots.read_text(encoding='utf-8'))['sources']['merge-reviewer'])


if __name__ == '__main__':
    unittest.main(verbosity=2)

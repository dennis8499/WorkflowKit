"""Release orchestration tests. All Git repositories/remotes and APIs are local fakes."""
from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import release_manager as release

def zip_bytes(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return stream.getvalue()

class GitFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template_temp = tempfile.TemporaryDirectory(prefix='release-template-')
        cls.addClassCleanup(cls.template_temp.cleanup)
        cls.template = Path(cls.template_temp.name)
        cls.template_heads, cls.template_trees = {}, {}
        for name in release.SPECS:
            root = cls.template / name
            root.mkdir()
            release.git(root, 'init', '-q', '-b', 'main')
            release.git(root, 'config', 'user.name', 'Test')
            release.git(root, 'config', 'user.email', 'test@example.invalid')
            release.git(root, 'remote', 'add', 'origin', f'https://github.com/test/{name}.git')
            path = root / release.SPECS[name]['version']
            path.parent.mkdir(parents=True, exist_ok=True)
            if name == 'GitlabWorkSpace':
                manifest = {'name': 'gitlab-workspace', 'version': '1.0.1'}
                path.write_bytes(release.encoded(manifest))
                (root / 'package-lock.json').write_bytes(release.encoded({**manifest, 'packages': {'': manifest}}))
                (root / 'release-target.json').write_bytes(release.encoded(
                    {'schema': 'gitlab-workspace/release-target/v1', 'version': '1.0.1',
                     'workflowKit': {'version': '1.0.0', 'descriptorSha256': '0' * 64}}))
                (root / 'README.md').write_text('WorkflowKit 1.0.0\n', encoding='utf-8')
                (root / 'CONTRIBUTING.md').write_text('Pinned WorkflowKit 1.0.0 release.\n', encoding='utf-8')
                (root / 'docs/releases').mkdir(parents=True)
                (root / 'docs/user-guide.md').write_text('Supports WorkflowKit 1.0.0.\n', encoding='utf-8')
                (root / 'docs/releases/v1.0.1.md').write_text('Release uses WorkflowKit 1.0.0.\n', encoding='utf-8')
                (root / 'resources').mkdir()
                (root / 'resources/workflow-kit-status.py').write_bytes(b'# Pinned helper\n')
                (root / 'resources/workflow-kit-status.json').write_bytes(b'{"versions": ["1.0.0"]}\n')
            else:
                path.write_text('1.0.0\n', encoding='utf-8')
            release.git(root, 'add', '--all')
            release.git(root, 'commit', '-q', '-m', 'source')
            cls.template_heads[name] = release.git(root, 'rev-parse', 'HEAD')
            cls.template_trees[name] = release.git(root, 'rev-parse', 'HEAD^{tree}')

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='release-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.workspace = self.root / '工作區 space'
        shutil.copytree(self.template, self.workspace)
        self.heads, self.trees = dict(self.template_heads), dict(self.template_trees)

    def api(self, changed=()):
        fixture = self

        class FakeAPI:
            def __init__(self):
                self.calls = []
                self.main = dict(fixture.heads)
                self.tags = {}
                self.contained = set()

            def latest(self, slug):
                return {'tag_name': 'v1.0.0'}

            def tag_sha(self, slug, tag):
                name = slug.split('/')[-1]
                return fixture.heads[name] if tag == 'v1.0.0' else self.tags.get((name, tag))

            def request(self, method, endpoint, body=None, raw=False):
                self.calls.append((method, endpoint, body))
                parts = endpoint.split('/')
                name = parts[2]
                if endpoint.endswith('/git/ref/heads/main'):
                    return {'object': {'sha': self.main[name]}}
                if '/compare/' in endpoint:
                    sha = parts[-1].split('...')[0]
                    return {'merge_base_commit': {'sha': sha if (name, sha) in self.contained else self.main[name]}}
                if '/git/commits/' in endpoint:
                    return {'tree': {'sha': '0' * 40 if name in changed else fixture.trees[name]}}
                if '/releases/tags/' in endpoint:
                    return None
                if method == 'POST' and endpoint.endswith('/git/refs'):
                    self.tags[name, body['ref'].removeprefix('refs/tags/')] = body['sha']
                    return {}
                raise AssertionError((method, endpoint))

        return FakeAPI()

    def plan(self, changed=('MergeReviewer',), versions=None):
        api = self.api(changed)
        versions = versions or {name: '1.0.1' for name in set(changed) | ({'WorkflowKit'} if set(changed) & release.WORKSPACE_UPSTREAMS else set())}
        return release.make_plan(self.workspace, versions, api), api

class PlanningTests(GitFixture):
    def test_kit_release_without_extension_checkout(self):
        (self.workspace / 'GitlabWorkSpace').rename(self.root / 'outside')
        api = self.api(release.WORKSPACE_UPSTREAMS)
        targets = {'MergeReviewer', 'ReleaseReviewer', 'code-base-llm-wiki', 'WorkflowKit'}
        versions = dict.fromkeys(targets, '1.0.1')
        plan = release.make_plan(self.workspace, versions, api, exclude_workbench=True)
        self.assertEqual(targets, set(plan['repositories']))
        self.assertEqual([sorted(targets - {'WorkflowKit'}), ['WorkflowKit']], plan['order'])
        runner = release.Runner(release.Journal(self.root / 'evidence', plan=plan), api)
        runner.verify_inputs()
        self.assertFalse(any('GitlabWorkSpace' in path for _, path, _ in api.calls))
        with self.assertRaisesRegex(release.ReleaseError, 'exclude-workbench'):
            release.make_plan(self.workspace, {'GitlabWorkSpace': '1.0.1'}, api, exclude_workbench=True)

    def test_grouped_checkout_paths_keep_upstream_integration_independent_of_extension(self):
        for name in release.SPECS:
            category = self.workspace / ('Extensions' if name == 'GitlabWorkSpace' else 'Skills')
            category.mkdir(exist_ok=True)
            shutil.move(str(self.workspace / name), str(category / name))
        plan, api = self.plan()
        self.assertTrue(release.repository_path(self.workspace, 'WorkflowKit').is_relative_to(self.workspace / 'Skills'))
        self.assertNotIn('GitlabWorkSpace', plan['repositories'])
        release.Runner(release.Journal(self.root / 'evidence', plan=plan), api).verify_inputs()

    def test_simultaneous_upstream_releases_keep_only_selected_dependencies(self):
        plan, _ = self.plan(changed=('MergeReviewer', 'ReleaseReviewer'),
                            versions={'MergeReviewer': '1.0.1', 'ReleaseReviewer': '1.0.1', 'WorkflowKit': '1.0.1'})
        self.assertEqual(['MergeReviewer', 'ReleaseReviewer'], plan['repositories']['WorkflowKit']['dependencies'])

    def test_no_changes_has_no_release_work(self):
        plan, api = self.plan(changed=(), versions={})
        self.assertFalse(any(row['selected'] for row in plan['repositories'].values()))
        self.assertEqual([[]], plan['order'])
        self.assertTrue(all(method == 'GET' for method, _, _ in api.calls))

    def test_changed_upstream_selects_only_it_and_workspace(self):
        plan, _ = self.plan()
        self.assertEqual([['MergeReviewer'], ['WorkflowKit']], plan['order'])
        self.assertEqual(['MergeReviewer'], plan['repositories']['WorkflowKit']['dependencies'])
        self.assertEqual(self.heads['MergeReviewer'], plan['repositories']['MergeReviewer']['candidate'])

    def test_workspace_only_does_not_revalidate_upstreams(self):
        plan, _ = self.plan(changed=('GitlabWorkSpace',))
        self.assertEqual([[], ['GitlabWorkSpace']], plan['order'])
        self.assertEqual([], plan['repositories']['GitlabWorkSpace']['dependencies'])

    def test_local_assessment_keeps_shipped_docs_and_detects_deletions(self):
        name = 'MergeReviewer'
        root = self.workspace / name
        self.assertEqual('review', release.assess(self.workspace, name)['decision'])
        release.git(root, 'tag', 'v1.0.0')
        (root / 'README.md').write_text('docs')
        (root / 'tests').mkdir()
        (root / 'tests/test_feature.py').write_text('testing')
        advice = release.assess(self.workspace, name)
        self.assertEqual(('no-release-needed', 2), (advice['decision'], advice['changed']))
        (root / release.SPECS[name]['version']).unlink()
        self.assertEqual([release.SPECS[name]['version']], release.assess(self.workspace, name)['deliveryPaths'])
        self.assertTrue(release.affects_delivery('GitlabWorkSpace', 'docs/user-guide.md'))
        self.assertFalse(release.affects_delivery('code-base-llm-wiki', '.github/workflows/release.yml'))
        self.assertTrue(release.affects_delivery('code-base-llm-wiki', '.github/copilot-instructions.md'))

    def test_kit_ships_its_root_readme_but_not_maintainer_docs(self):
        name = 'WorkflowKit'
        root = self.workspace / name
        release.git(root, 'tag', 'v1.0.0')
        notes = root / 'docs' / 'independent-releases.md'
        notes.parent.mkdir(exist_ok=True)
        notes.write_text('Operator guide', encoding='utf-8')
        self.assertEqual('no-release-needed', release.assess(self.workspace, name)['decision'])
        (root / 'README.md').write_text('Included in the standalone ZIP', encoding='utf-8')
        self.assertEqual(['README.md'], release.assess(self.workspace, name)['deliveryPaths'])

    def test_each_target_can_plan_and_resume_with_no_siblings(self):
        for name in release.SPECS:
            with self.subTest(name=name):
                folder = self.root / ('only-' + name)
                shutil.copytree(self.workspace / name, folder / name)
                api = self.api([name])
                plan = release.make_plan(folder, {name: '1.0.1'}, api)
                self.assertEqual({name}, set(plan['repositories']))
                self.assertEqual([name], [target for group in plan['order'] for target in group])
                journal = release.Journal(folder / 'evidence', plan=plan)
                resumed = release.Journal(journal.root, run_id=plan['id'])
                runner = release.Runner(resumed, api)
                runner.verify_inputs()
                runner.checkout(name)
                if name == 'GitlabWorkSpace':
                    before = (runner.tree(name) / 'release-target.json').read_bytes()
                    runner.prepare(name)
                    self.assertEqual(before, (runner.tree(name) / 'release-target.json').read_bytes())
                self.assertTrue(all(method == 'GET' and f'/{name}/' in url for method, url, _ in api.calls))

    def test_unselected_dirty_kit_does_not_block_reviewer(self):
        (self.workspace / 'WorkflowKit' / 'personal.txt').write_text('local')
        plan, api = self.plan(versions={'MergeReviewer': '1.0.1'})
        self.assertEqual([['MergeReviewer']], plan['order'])
        self.assertTrue(all('/MergeReviewer/' in url for _, url, _ in api.calls))

    def test_invalid_use_never_queries_unrelated_repositories(self):
        api = self.api()
        for dep in ['MergeReviewer', 'WorkflowKit', 'GitlabWorkSpace', 'oops']:
            with self.assertRaises(release.ReleaseError):
                release.make_plan(self.workspace, {'MergeReviewer': '1.0.1'}, api, use={dep: '1.0.0'})
        self.assertFalse(api.calls)

    @staticmethod
    def kit_interface():
        return {'package': 'gitlab-workspace-kit', 'workspaceContract': 2, 'installerApi': 1, 'statusApi': 1,
                'minimumExtensionVersion': '0.49.0', 'profiles': ['group', 'repository']}

    def test_pinned_kit_must_be_compatible_with_the_extension(self):
        release.check_workspace_compatibility(self.kit_interface(), '0.49.0')
        for change in [{'workspaceContract': 1}, {'installerApi': True}, {'statusApi': 2},
                       {'minimumExtensionVersion': '0.50.0'}, {'profiles': ['group']}, {'package': 'unknown'}]:
            with self.subTest(change=change), self.assertRaises(release.ReleaseError):
                release.check_workspace_compatibility({**self.kit_interface(), **change}, '0.49.0')

    def test_extension_uses_exact_published_kit_without_its_checkout(self):
        (self.workspace / 'WorkflowKit').rename(self.root / 'absent')
        api = self.api(['GitlabWorkSpace'])
        original = api.request
        version = '1.0.0'
        files = dict.fromkeys(release.expected_assets('WorkflowKit', version), b'payload')
        metadata = {key: {'name': filename, 'sha256': release.digest(files[filename]), 'size': len(files[filename])}
                    for key, filename in (('package', 'gitlab-workspace-kit-1.0.0.zip'),
                                          ('installer', 'workflowkit-installer-1.0.0.py'))}
        files['release.json'] = release.encoded({'schema': 'workflowkit-release/v1', 'version': version,
                                                 **self.kit_interface(), 'assets': metadata})
        files['SHA256SUMS'] = ''.join(f'{release.digest(data)}  {name}\n'
            for name, data in files.items() if name != 'SHA256SUMS').encode()
        assets = [{'name': name, 'digest': 'sha256:' + release.digest(data)} for name, data in files.items()]
        published = {'tag_name': 'v' + version, 'draft': False, 'prerelease': False,
                     'assets': assets, 'html_url': 'https://example.invalid'}
        api.request = lambda method, url: published if '/WorkflowKit/releases/tags/' in url else original(method, url)
        api.download = lambda item: files[item['name']]
        plan = release.make_plan(self.workspace, {'GitlabWorkSpace': '1.0.1'}, api, use={'WorkflowKit': version})
        self.assertEqual({'GitlabWorkSpace'}, set(plan['repositories']))
        runner = release.Runner(release.Journal(self.root / 'evidence', plan=plan), api)
        runner.verify_inputs()
        runner.checkout('GitlabWorkSpace')
        runner.prepare('GitlabWorkSpace')
        target = json.loads((runner.tree('GitlabWorkSpace') / 'release-target.json').read_bytes())
        self.assertEqual(release.digest(files['release.json']), target['workflowKit']['descriptorSha256'])
        files['release.json'] += b' '
        with self.assertRaisesRegex(release.ReleaseError, 'differs from frozen'):
            runner.pinned_files('WorkflowKit')
        assets[0]['digest'] = 'sha256:' + '1' * 64
        with self.assertRaisesRegex(release.ReleaseError, 'Pinned release changed'):
            runner.verify_inputs()

    def test_unchanged_repo_cannot_be_accidentally_released(self):
        with self.assertRaisesRegex(release.ReleaseError, 'unchanged'):
            self.plan(versions={'MergeReviewer': '1.0.1', 'GitlabWorkSpace': '1.0.1', 'ReleaseReviewer': '1.0.1'})

    def test_dirty_candidate_is_rejected(self):
        (self.workspace / 'MergeReviewer' / 'uncommitted.txt').write_text('personal')
        with self.assertRaisesRegex(release.ReleaseError, 'uncommitted'):
            self.plan()

    def test_published_version_cannot_be_reused(self):
        with self.assertRaisesRegex(release.ReleaseError, 'exceed'):
            self.plan(versions={'MergeReviewer': '1.0.0', 'WorkflowKit': '1.0.1'})

    def test_target_tag_conflict_is_rejected(self):
        api = self.api(('MergeReviewer',))
        api.tags['MergeReviewer', 'v1.0.1'] = 'a' * 40
        with self.assertRaisesRegex(release.ReleaseError, 'exists'):
            release.make_plan(self.workspace, {'MergeReviewer': '1.0.1', 'WorkflowKit': '1.0.1'}, api)

    def test_workspace_target_version_mismatch_is_rejected_before_remote_writes(self):
        api = self.api(('GitlabWorkSpace',))
        with self.assertRaisesRegex(release.ReleaseError, 'matching package, lockfile and release-target'):
            release.make_plan(self.workspace, {'GitlabWorkSpace': '1.0.2'}, api)
        self.assertTrue(all(method == 'GET' for method, _, _ in api.calls))
        self.assertEqual('', release.git(self.workspace / 'GitlabWorkSpace', 'status', '--porcelain'))

    def test_current_readme_version_changes_without_rewriting_history(self):
        root = self.workspace / 'ReleaseReviewer'
        (root / 'README.md').write_text('# Reviewer\n\nCurrent **1.0.0**\n\n## Install\nDownload release-reviewer-1.0.0.zip\n\n## 1.0.0 history\nHistory 1.0.0.\nHistorical dist/release-reviewer-1.0.0.zip\n', encoding='utf-8')
        release.bump_version(root, 'ReleaseReviewer', '1.0.1')
        text = (root / 'README.md').read_text(encoding='utf-8')
        self.assertIn('Current **1.0.1**', text)
        self.assertIn('## 1.0.0 history\nHistory 1.0.0.', text)
        self.assertIn('Download release-reviewer-1.0.1.zip', text)
        self.assertIn('Historical dist/release-reviewer-1.0.0.zip', text)

    def test_workspace_current_release_highlights_follow_pins_without_rewriting_older_history(self):
        root = self.workspace / 'GitlabWorkSpace'
        (root / 'README.md').write_text('# Workspace\n\n## 1.0.1 更新\nWiki 0.6.3\n\n## 1.0.0 更新\nWiki 0.6.3\n\n## 0.9.0 更新\nWiki 0.6.3\n', encoding='utf-8')
        release.refresh_workspace_readme(root, [('Wiki', '0.6.3', '0.6.4')])
        text = (root / 'README.md').read_text(encoding='utf-8')
        self.assertIn('## 1.0.1 更新\nWiki 0.6.4', text)
        self.assertIn('## 1.0.0 更新\nWiki 0.6.3', text)
        self.assertIn('## 0.9.0 更新\nWiki 0.6.3', text)

    def test_standalone_kit_readme_uses_version_file_without_extension_manifest(self):
        root = self.workspace / 'WorkflowKit'
        (root / 'README.md').write_text('# WorkflowKit\n\nWiki 0.7.2\n\n## 1.0.0 更新\nWiki 0.7.2\n\n## 0.9.0 更新\nWiki 0.7.2\n', encoding='utf-8')
        self.assertFalse((root / 'package.json').exists())
        release.refresh_workspace_readme(root, [('Wiki', '0.7.2', '0.7.3')])
        text = (root / 'README.md').read_text(encoding='utf-8')
        self.assertIn('# WorkflowKit\n\nWiki 0.7.3', text)
        self.assertIn('## 1.0.0 更新\nWiki 0.7.3', text)
        self.assertIn('## 0.9.0 更新\nWiki 0.7.2', text)

    def test_workflowkit_readme_updates_installation_and_preserves_release_history(self):
        root = self.workspace / 'WorkflowKit'
        readme = root / 'README.md'
        version_file = root / 'VERSION'
        history = (
            '1.12.4 整合 MergeReviewer 0.25.0。詳見 [1.12.4 發行說明]'
            '(https://github.com/test/WorkflowKit/blob/main/docs/releases/v1.12.4.md)。\n\n'
        )
        install = (
            '## 安裝\n\n下載 `gitlab-workspace-kit-{archive}.zip`。'
            '[WorkflowKit {release} 正式附件](https://github.com/test/WorkflowKit/releases/tag/v{release})\n\n'
            '```powershell\n'
            'python -X utf8 -B install.py status C:\\projects\\MyProject --expected-version {status}\n'
            '```\n\n'
        )
        historical_section = '## 1.12.4 更新\n\nMergeReviewer 0.25.0\n'
        expected = (
            '# WorkflowKit\n\nWorkflowKit 1.12.5 內含 MergeReviewer 0.25.1。\n\n'
            + history
            + install.format(archive='1.12.5', release='1.12.5', status='1.12.5')
            + historical_section
        )
        cases = (
            ('aligned', '1.12.4', '1.12.4', '1.12.4', '1.12.4'),
            ('stale_references', '1.12.4', '1.12.3', '1.12.3', '1.12.1'),
            ('interrupted_bump', '1.12.5', '1.12.4', '1.12.4', '1.12.4'),
        )
        for case, version, archive, release_version, status in cases:
            with self.subTest(case=case):
                version_file.write_text(version + '\n', encoding='utf-8')
                readme.write_text(
                    '# WorkflowKit\n\nWorkflowKit 1.12.4 內含 MergeReviewer 0.25.0。\n\n'
                    + history
                    + install.format(archive=archive, release=release_version, status=status)
                    + historical_section,
                    encoding='utf-8',
                )
                release.bump_version(root, 'WorkflowKit', '1.12.5')
                release.refresh_workspace_readme(root, [('MergeReviewer', '0.25.0', '0.25.1')])
                self.assertEqual('1.12.5\n', version_file.read_text(encoding='utf-8'))
                self.assertEqual(expected, readme.read_text(encoding='utf-8'))

class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.plan = {'schema': release.SCHEMA, 'id': '20261016T010101Z-1234abcd', 'repositories': {}}
        self.journal = release.Journal(self.root, plan=self.plan)

    def test_successful_step_is_not_repeated_after_reopen(self):
        calls = []
        result = self.journal.step('package', lambda: calls.append(1) or {'sha256': 'abc'})
        reopened = release.Journal(self.root, run_id=self.plan['id'])
        self.assertEqual(result, reopened.step('package', lambda: self.fail('repeated package')))
        self.assertEqual([1], calls)

    def test_failed_and_interrupted_steps_resume_and_preserve_attempt(self):
        with self.assertRaisesRegex(RuntimeError, 'injected'):
            self.journal.step('upload', lambda: (_ for _ in ()).throw(RuntimeError('injected')))
        self.journal.step('upload', lambda: {'ok': True})
        self.assertEqual(2, self.journal.state['steps']['upload']['attempt'])
        self.assertEqual('success', self.journal.state['steps']['upload']['status'])
        self.assertGreaterEqual(self.journal.state['steps']['upload']['seconds'], 0)

    def test_external_verification_can_be_forced_on_resume(self):
        calls = []
        for _ in range(2):
            self.journal.step('verify', lambda: calls.append(1), reuse=False)
        self.assertEqual(2, len(calls))

    def test_modified_plan_is_rejected(self):
        path = self.journal.directory / 'plan.json'
        plan = dict(self.plan, workers=500)
        path.write_bytes(release.encoded(plan))
        with self.assertRaisesRegex(release.ReleaseError, 'changed'):
            release.Journal(self.root, run_id=self.plan['id'])

    def test_live_lock_is_not_stolen_even_on_resume(self):
        with self.journal.lock():
            with self.assertRaisesRegex(release.ReleaseError, 'lock'):
                with self.journal.lock(resume=True):
                    self.fail('stole lock')
        self.assertFalse((self.root / 'release.lock').exists())

    def test_dead_owner_same_run_is_recoverable_only_on_resume(self):
        (self.root / 'release.lock').write_bytes(release.encoded({'runId': self.plan['id'], 'pid': 99999999}))
        with patch.object(release, 'pid_alive', return_value=False):
            with self.assertRaises(release.ReleaseError):
                with self.journal.lock():
                    pass
            with self.journal.lock(resume=True):
                self.assertTrue((self.root / 'release.lock').exists())

    def test_run_id_cannot_escape_evidence_root(self):
        with self.assertRaises(release.ReleaseError):
            release.Journal(self.root, run_id='../other')

    def test_custom_evidence_destination_still_shares_workspace_lock(self):
        workspace = self.root / 'workspace'
        plan = dict(self.plan, workspace=str(workspace))
        first = release.Journal(self.root / 'one', plan=plan)
        second = release.Journal(self.root / 'two', plan=dict(plan, id='20261016T010102Z-1234abcd'))
        with first.lock():
            with self.assertRaisesRegex(release.ReleaseError, 'lock'):
                with second.lock():
                    self.fail('A different evidence path bypassed workspace ownership')

class ArchiveTests(unittest.TestCase):
    def test_archive_boundary_checks(self):
        for path in ('../outside', '/absolute', 'C:/outside'):
            with self.subTest(path=path), self.assertRaises(release.ReleaseError):
                release.safe_entries(zip_bytes({path: b'x'}))
        # zipfile normalizes backslashes when creating archives on Windows.
        raw = zip_bytes({'a/b': b'x'}).replace(b'a/b', b'a\\b')
        with self.assertRaises(release.ReleaseError):
            release.safe_entries(raw)

    def test_case_colliding_paths_are_rejected(self):
        with self.assertRaises(release.ReleaseError):
            release.safe_entries(zip_bytes({'A': b'1', 'a': b'2'}))

    def test_incomplete_or_changed_checksum_manifest_fails(self):
        data = {'one.zip': b'one', 'two.zip': b'two'}
        partial = f'{release.digest(data["one.zip"])}  one.zip\n'.encode()
        with self.assertRaisesRegex(release.ReleaseError, 'Incomplete'):
            release.verify_checksums(dict(data, SHA256SUMS=partial))
        wrong = b'0' * 64 + b'  one.zip\n'
        with self.assertRaisesRegex(release.ReleaseError, 'Invalid'):
            release.verify_checksums({'one.zip': b'one', 'one.zip.sha256': wrong})

    def test_full_checksums_pass(self):
        data = {'one.zip': b'one'}
        data['SHA256SUMS'] = f'{release.digest(b"one")}  one.zip\n'.encode()
        release.verify_checksums(data)

    def test_pins_update_preserves_unrelated_source(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'builder.py'
            path.write_text('# before\nPINNED_SOURCES = ({"id": "one"},)\n# after\n', encoding='utf-8')
            release.rewrite_pins(path, [{'id': 'two', 'version': '1.2.3'}])
            result = path.read_text(encoding='utf-8')
            self.assertTrue(result.startswith('# before\n'))
            self.assertTrue(result.endswith('# after\n'))
            namespace = {}
            exec(result, namespace)
            self.assertEqual('two', namespace['PINNED_SOURCES'][0]['id'])

class WorkflowKitDeliveryTests(unittest.TestCase):
    WIKI_VERSION = '.agents/skills/codebase-wiki/VERSION'
    PROFILE = '.agents/gitlab-workspace-kit/profile.md'
    RAW_VERSION = b'upstream version\n'
    INSTALLED_VERSION = b'native installed version\n'

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='release-delivery-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        directory = self.root / 'evidence'
        directory.mkdir()
        journal = SimpleNamespace(directory=directory, plan={
            'id': 'fixture', 'workspace': str(self.root),
            'repositories': {'WorkflowKit': {'targetVersion': '1.2.3'}}})
        self.runner = release.Runner(journal, None)

    def public_files(self, overrides=None, installed_hash=None):
        # A small published installer exercises staged imports and real offline
        # subprocess installs without depending on a prebuilt Workspace package.
        installer = (f'CONFIG = {overrides or {}!r}\n'
                     f'WIKI = {self.WIKI_VERSION!r}\nPROFILE = {self.PROFILE!r}\n'
                     f'RAW_VERSION = {self.RAW_VERSION!r}\n'
                     f'INSTALLED_VERSION = {self.INSTALLED_VERSION!r}\n'
                     f'WIKI_INSTALLED_VERSION_SHA256 = {release.digest(self.INSTALLED_VERSION)!r}\n'
                     + textwrap.dedent(r'''
            import hashlib
            import json
            from pathlib import Path
            import sys

            MARKER = '.gitlab-workspace/tool-manifests/workflow-kit.json'

            def verify_installed(root, installed):
                if installed.get('nativeState') != 'authenticated':
                    raise RuntimeError('Native Wiki state differs')
                if (root / PROFILE).read_bytes() != b'profile contents\n':
                    raise RuntimeError('Native managed file differs from the reviewed profile')
                for relative, expected in installed['files'].items():
                    if hashlib.sha256((root / relative).read_bytes()).hexdigest() != expected:
                        raise RuntimeError('Native managed file differs')

            if __name__ == '__main__':
                target = Path(sys.argv[sys.argv.index('--target') + 1])
                archive = Path(sys.argv[sys.argv.index('--archive') + 1])
                version = '1.2.3'
                profile = sys.argv[sys.argv.index('--profile') + 1]
                options = CONFIG.get(profile, {})
                wiki = INSTALLED_VERSION if profile == 'group' else RAW_VERSION
                payload = {WIKI: options.get('wikiVersion', wiki),
                           PROFILE: options.get('profileData', b'profile contents\n')}
                for relative, content in payload.items():
                    destination = target / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(content)
                installed = {'version': version, 'profile': profile,
                             'archiveSha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                             'files': {p: hashlib.sha256(data).hexdigest() for p, data in payload.items()},
                             'nativeState': 'authenticated'}
                installed.update(options.get('marker', {}))
                marker = target / MARKER
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(json.dumps(installed), encoding='utf-8')
                print(json.dumps({'version': options.get('receiptVersion', version), 'profile': profile}))
            ''')).encode('utf-8')
        tree = self.runner.tree('WorkflowKit')
        release.atomic_write(tree / 'resources/workflow-kit-installer.py', installer)
        release.atomic_write(tree / 'scripts/verify-release.py', b'def verify(root): pass\n')
        fields = {'files': {self.WIKI_VERSION: release.digest(self.RAW_VERSION),
                            self.PROFILE: release.digest(b'profile contents\n')}}
        manifest = {'version': '1.2.3',
                    'wikiInstalledVersionSha256': installed_hash or release.digest(self.INSTALLED_VERSION),
                    'profiles': {'group': fields, 'repository': fields}}
        kit = zip_bytes({'workflow-kit/manifest.json': release.encoded(manifest)})
        return {'workflowkit-installer-1.2.3.py': installer, 'gitlab-workspace-kit-1.2.3.zip': kit}

    def test_official_installer_authenticates_both_profiles_with_group_version_rewrite(self):
        result = self.runner.verify_workflowkit(self.public_files())
        self.assertTrue(result['standalone'])
        self.assertTrue(result['installedWikiVersionContractVerified'])
        self.assertEqual(['group', 'repository'], [row['profile'] for row in result['offlineInstalls']])
        self.assertTrue(all(row['nativeStateVerified'] and row['installedStateFilesVerified'] == 2
                            for row in result['offlineInstalls']))

    def test_manifest_and_official_installer_version_contract_must_agree(self):
        with self.assertRaisesRegex(release.ReleaseError, 'disagree on installed Wiki VERSION'):
            self.runner.verify_workflowkit(self.public_files(installed_hash='0' * 64))

    def test_group_version_tampering_and_repository_version_rewrite_are_rejected(self):
        for profile, version in (('group', self.RAW_VERSION), ('group', b'tampered\n'),
                                 ('repository', self.INSTALLED_VERSION)):
            with self.subTest(profile=profile, version=version), self.assertRaisesRegex(release.ReleaseError, 'Wiki VERSION differs'):
                self.runner.verify_workflowkit(self.public_files({profile: {'wikiVersion': version}}))

    def test_other_managed_files_keep_original_payload_hashes(self):
        for profile in ('group', 'repository'):
            with self.subTest(profile=profile), self.assertRaisesRegex(RuntimeError, 'differs from the reviewed profile'):
                self.runner.verify_workflowkit(self.public_files({profile: {'profileData': b'tampered\n'}}))

    def test_installed_marker_identity_and_cli_receipt_must_match_public_archive(self):
        for profile in ('group', 'repository'):
            for field in ('version', 'profile', 'archiveSha256'):
                with self.subTest(profile=profile, field=field), self.assertRaisesRegex(release.ReleaseError, 'receipt identity'):
                    self.runner.verify_workflowkit(self.public_files({profile: {'marker': {field: 'wrong'}}}))
            with self.subTest(profile=profile, field='receiptVersion'), self.assertRaisesRegex(release.ReleaseError, 'receipt identity'):
                self.runner.verify_workflowkit(self.public_files({profile: {'receiptVersion': 'wrong'}}))

    def test_native_installed_state_cannot_be_bypassed_by_matching_payload_hashes(self):
        for profile in ('group', 'repository'):
            with self.subTest(profile=profile), self.assertRaisesRegex(RuntimeError, 'Native Wiki state differs'):
                self.runner.verify_workflowkit(self.public_files({profile: {'marker': {'nativeState': 'tampered'}}}))

    def test_public_installer_must_equal_committed_source_before_execution(self):
        files = self.public_files()
        (self.runner.tree('WorkflowKit') / 'resources/workflow-kit-installer.py').write_bytes(b'changed')
        with self.assertRaisesRegex(release.ReleaseError, 'installer differs from committed WorkflowKit source'):
            self.runner.verify_workflowkit(files)

class ResumeTests(GitFixture):
    def test_extension_pauses_and_resumes_only_for_the_verified_commit_tag(self):
        name = 'GitlabWorkSpace'
        plan, api = self.plan(changed=(name,))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        sha = self.heads[name]
        journal.repo(name, releaseSha=sha)
        runner = release.Runner(journal, api)
        runner.checkout = Mock(return_value={})
        runner.prepare = Mock(return_value={'sha': sha})
        runner.ci_contract = Mock(return_value={'cells': ['windows-current']})
        runner.push = Mock(return_value={'sha': sha})
        runner.wait_ci = Mock(return_value={'runId': 123, 'url': 'https://example.invalid/run/123', 'jobs': []})
        runner.verify = Mock(return_value={'url': 'https://example.invalid/release'})

        git = release.git
        with patch.object(release, 'git', side_effect=lambda root, *args: (
                git(root, *args) if root == self.workspace / name else sha if args[0] == 'rev-parse' else '')):
            self.assertEqual('awaiting-desktop-verification', runner.run()['status'])
            self.assertEqual(123, journal.state['repositories'][name]['awaitingDesktop']['ciRunId'])
            self.assertNotIn(name + '/tag', journal.state['steps'])
            runner.verify.assert_not_called()

            api.tags[name, 'v1.0.1'] = 'b' * 40
            with self.assertRaisesRegex(release.ReleaseError, 'conflicts'):
                runner.run(resume=True)

            api.tags[name, 'v1.0.1'] = sha
            api.main[name] = 'c' * 40
            api.contained.add((name, sha))
            self.assertEqual('complete', runner.run(resume=True)['status'])
        runner.ci_contract.assert_called_once_with(name)
        runner.push.assert_called_once_with(name)
        runner.verify.assert_called_once_with(name)
        self.assertEqual(['windows-current'], runner.wait_ci.call_args_list[0].kwargs['cells'])
        self.assertTrue(all(method == 'GET' for method, _, _ in api.calls))

    def test_verified_upstream_may_advance_while_desktop_validation_is_pending(self):
        name = 'WorkflowKit'
        plan, api = self.plan(changed=(name, 'GitlabWorkSpace'))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        sha = self.heads[name]
        journal.repo(name, releaseSha=sha)
        journal.step(name + '/publish', lambda: {})
        journal.step(name + '/verify', lambda: {})
        with self.assertRaises(TimeoutError):
            journal.step(name + '/verify', Mock(side_effect=TimeoutError), reuse=False)
        api.main[name] = 'b' * 40
        api.contained.add((name, sha))
        runner = release.Runner(journal, api)
        runner.verify_inputs()
        api.contained.clear()
        with self.assertRaisesRegex(release.ReleaseError, 'release source is no longer in main'):
            runner.verify_inputs()

    def test_unrecognized_dependency_requires_a_new_plan_before_api_calls(self):
        plan, api = self.plan(changed=('MergeReviewer',),
                             versions={'MergeReviewer': '1.0.1', 'WorkflowKit': '1.0.1'})
        plan['repositories']['WorkflowKit']['dependencies'].append('unlisted-component')
        journal = release.Journal(self.root / 'evidence', plan=plan)
        api.calls.clear()
        with self.assertRaisesRegex(release.ReleaseError, 'create a new release plan'):
            release.Runner(journal, api).verify_inputs()
        self.assertEqual([], api.calls)

    def ci_fixture(self, plan, journal, conclusions, attempt=1):
        name = 'MergeReviewer'
        source = plan['repositories'][name]
        sha = self.heads[name]
        journal.repo(name, releaseSha=sha)
        run = {'id': 123, 'head_sha': sha, 'head_branch': 'main', 'event': 'push',
               'head_repository': {'full_name': source['slug']}, 'status': 'completed',
               'conclusion': 'success', 'run_attempt': attempt, 'html_url': 'https://example.invalid/run/123'}
        cells = ('windows-py3.10', 'windows-py3.14')

        class FakeCI:
            def pages(self, endpoint, field):
                if field == 'workflow_runs':
                    return [run]
                current = int(endpoint.split('/attempts/')[1].split('/')[0])
                return [{'name': f'Validate [{cell}]', 'conclusion': conclusions.get((current, cell), 'success'),
                         'started_at': '2026-10-16T01:00:00Z', 'completed_at': '2026-10-16T01:00:10Z'}
                        for cell in cells if conclusions.get((current, cell)) != 'missing']

        return release.Runner(journal, FakeCI(), poll_seconds=0), run

    def test_ci_missing_or_skipped_required_cell_is_never_success(self):
        for conclusion in ('missing', 'skipped', 'cancelled', 'failure'):
            with self.subTest(conclusion=conclusion):
                plan, _ = self.plan()
                journal = release.Journal(self.root / ('evidence-' + conclusion), plan=plan)
                runner, _ = self.ci_fixture(plan, journal, {(1, 'windows-py3.14'): conclusion})
                with self.assertRaises(release.ReleaseError):
                    runner.wait_ci('MergeReviewer', cells=('windows-py3.10', 'windows-py3.14'))

    def test_ci_failed_job_attempt_can_combine_only_same_run_previous_successes(self):
        plan, _ = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        conclusions = {(1, 'windows-py3.14'): 'failure'}
        conclusions.update({(2, cell): 'missing' for cell in ('windows-py3.10',)})
        runner, _ = self.ci_fixture(plan, journal, conclusions, attempt=2)
        result = runner.wait_ci('MergeReviewer', cells=('windows-py3.10', 'windows-py3.14'))
        self.assertEqual(2, result['attempt'])
        self.assertEqual(2, len(result['jobs']))
        self.assertEqual(3, len(result['attemptJobs']))
        self.assertTrue(all(job['conclusion'] == 'success' for job in result['jobs']))

    def test_ci_foreign_repository_run_cannot_satisfy_candidate(self):
        plan, _ = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner, run = self.ci_fixture(plan, journal, {})
        run['head_repository']['full_name'] = 'attacker/MergeReviewer'
        runner.timeout = 0.001
        with self.assertRaisesRegex(release.ReleaseError, 'Timed out'):
            runner.wait_ci('MergeReviewer', cells=('windows-py3.10', 'windows-py3.14'))

    def test_ci_duplicate_cell_cannot_be_hidden_by_name_dictionary(self):
        plan, _ = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner, _ = self.ci_fixture(plan, journal, {})
        original_pages = runner.api.pages

        def duplicate(endpoint, field):
            values = original_pages(endpoint, field)
            return values + [values[0]] if field == 'jobs' else values

        runner.api.pages = duplicate
        with self.assertRaisesRegex(release.ReleaseError, 'Duplicate'):
            runner.wait_ci('MergeReviewer', cells=('windows-py3.10', 'windows-py3.14'))

    def test_partial_run_preserves_success_and_resumes_only_failed_dependency(self):
        plan, api = self.plan(changed=('MergeReviewer', 'ReleaseReviewer'))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        events = []
        failures = {'ReleaseReviewer'}

        class FixtureRunner(release.Runner):
            def verify_inputs(self):
                pass

            def release_repo(self, name, resume):
                def checks():
                    events.append(name + '/ci')
                    if name in failures:
                        raise release.ReleaseError('injected failure')
                    return {'ok': True}
                self.journal.step(name + '/ci', checks)
                self.journal.step(name + '/verify', lambda: {'url': 'https://example.invalid/' + name}, reuse=False)

        runner = FixtureRunner(journal, api)
        with self.assertRaisesRegex(release.ReleaseError, 'injected'):
            runner.run()
        self.assertEqual('partial', journal.state['status'])
        self.assertNotIn('WorkflowKit/ci', events)
        failures.clear()
        runner.run(resume=True)
        self.assertEqual('complete', journal.state['status'])
        self.assertEqual(1, events.count('MergeReviewer/ci'))
        self.assertEqual(2, events.count('ReleaseReviewer/ci'))
        self.assertEqual('WorkflowKit/ci', events[-1])
        self.assertTrue((journal.directory / 'report.md').exists())

    def test_changed_candidate_invalidates_run_before_any_stage(self):
        plan, api = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        (self.workspace / 'MergeReviewer' / 'personal.txt').write_text('changed')
        with self.assertRaisesRegex(release.ReleaseError, 'changed'):
            release.Runner(journal, api).run()
        self.assertEqual({}, journal.state['steps'])

    def test_isolated_clone_does_not_change_user_branch_or_source(self):
        plan, api = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('MergeReviewer')
        self.assertTrue(runner.tree('MergeReviewer').is_relative_to(self.workspace / '.release-worktrees'))
        self.assertEqual('false', release.git(runner.tree('MergeReviewer'), 'config', '--get', 'core.autocrlf'))
        self.assertEqual(release.git(self.workspace / 'MergeReviewer', 'show',
                                    'HEAD:skills/merge-reviewer/VERSION', raw=True),
                         (runner.tree('MergeReviewer') / 'skills/merge-reviewer/VERSION').read_bytes())
        result = runner.prepare('MergeReviewer')
        self.assertNotEqual(self.heads['MergeReviewer'], result['sha'])
        self.assertEqual(self.heads['MergeReviewer'], release.git(self.workspace / 'MergeReviewer', 'rev-parse', 'HEAD'))
        self.assertEqual('main', release.git(self.workspace / 'MergeReviewer', 'branch', '--show-current'))
        self.assertEqual('', release.git(self.workspace / 'MergeReviewer', 'status', '--porcelain'))
        self.assertEqual('1.0.1\n', (runner.tree('MergeReviewer') / 'skills/merge-reviewer/VERSION').read_text())
        # Recovery after commit but before journal step completion returns exactly the same commit.
        self.assertEqual(result, runner.prepare('MergeReviewer'))

    def test_extension_preparation_keeps_committed_workflowkit_status_files(self):
        plan, api = self.plan(changed=('WorkflowKit', 'GitlabWorkSpace'))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('GitlabWorkSpace')
        descriptor = release.encoded({'schema': 'workflowkit-release/v1', 'version': '1.0.1'})
        kit_sha = 'a' * 40
        journal.repo('WorkflowKit', releaseSha=kit_sha)
        download = journal.directory / 'downloads' / 'WorkflowKit'
        download.mkdir(parents=True)
        (download / 'release.json').write_bytes(descriptor)
        release.atomic_write(journal.directory / 'verification' / 'WorkflowKit.json', release.encoded({
            'sourceSha': kit_sha,
            'assets': [{'name': 'release.json', 'bytes': len(descriptor), 'sha256': release.digest(descriptor)}],
        }))
        runner.prepare('GitlabWorkSpace')
        extension = runner.tree('GitlabWorkSpace')
        for filename in ('workflow-kit-status.py', 'workflow-kit-status.json'):
            relative = Path('resources') / filename
            self.assertEqual((self.workspace / 'GitlabWorkSpace' / relative).read_bytes(),
                             (extension / relative).read_bytes())
        target = json.loads((extension / 'release-target.json').read_text(encoding='utf-8'))
        self.assertEqual('1.0.1', target['workflowKit']['version'])
        self.assertEqual(release.digest(descriptor), target['workflowKit']['descriptorSha256'])
        for relative in ('README.md', 'CONTRIBUTING.md', 'docs/user-guide.md', 'docs/releases/v1.0.1.md'):
            content = (extension / relative).read_text(encoding='utf-8')
            self.assertIn('1.0.1', content)
            self.assertNotIn('1.0.0', content)
        self.assertFalse(runner.tree('WorkflowKit').exists())

    def test_extension_preparation_rejects_unverified_workflowkit_descriptor(self):
        plan, api = self.plan(changed=('WorkflowKit', 'GitlabWorkSpace'))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('GitlabWorkSpace')
        descriptor = release.encoded({'schema': 'workflowkit-release/v1', 'version': '1.0.0'})
        kit_sha = 'a' * 40
        journal.repo('WorkflowKit', releaseSha=kit_sha)
        download = journal.directory / 'downloads' / 'WorkflowKit'
        download.mkdir(parents=True)
        (download / 'release.json').write_bytes(descriptor)
        release.atomic_write(journal.directory / 'verification' / 'WorkflowKit.json', release.encoded({
            'sourceSha': kit_sha,
            'assets': [{'name': 'release.json', 'bytes': len(descriptor), 'sha256': release.digest(descriptor)}],
        }))
        with self.assertRaisesRegex(release.ReleaseError, 'differs from the planned release'):
            runner.prepare('GitlabWorkSpace')

    def test_wiki_preparation_refreshes_only_metadata_and_keeps_notes_external(self):
        plan, api = self.plan(changed=('code-base-llm-wiki',))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('code-base-llm-wiki')
        calls = []
        log = journal.directory / 'preparation.log'
        report = {'wiki_ready': True, 'baseline': self.heads['code-base-llm-wiki'],
                  'version': '1.0.1', 'snapshot_id': 'sha256:' + 'a' * 64}
        log.write_text('[]\n' + json.dumps(report), encoding='utf-8')
        runner.command = lambda name, label, command: calls.append(command) or {'exitCode': 0, 'log': str(log)}
        runner.prepare('code-base-llm-wiki')
        self.assertEqual(1, len(calls))
        self.assertIn('tools/prepare_release.py', calls[0])
        self.assertEqual(self.heads['code-base-llm-wiki'], calls[0][calls[0].index('--baseline') + 1])
        self.assertFalse((runner.tree('code-base-llm-wiki') / 'docs/releases').exists())
        self.assertTrue((journal.directory / 'notes/code-base-llm-wiki.json').is_file())

    def test_wiki_preparation_requires_the_analyzed_candidate_snapshot(self):
        plan, api = self.plan(changed=('code-base-llm-wiki',))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('code-base-llm-wiki')
        log = journal.directory / 'preparation.log'
        report = {'wiki_ready': True, 'baseline': self.heads['code-base-llm-wiki'], 'version': '1.0.1'}
        log.write_text('[]\n' + json.dumps(report), encoding='utf-8')
        runner.command = lambda *args: {'log': str(log)}
        with self.assertRaisesRegex(release.ReleaseError, 'candidate snapshot'):
            runner.prepare('code-base-llm-wiki')
        self.assertNotIn('code-base-llm-wiki', journal.state['repositories'])
        self.assertFalse((journal.directory / 'notes/code-base-llm-wiki.json').exists())

    def versioned_wiki(self, ready=True):
        root = self.workspace / 'code-base-llm-wiki'
        (root / 'VERSION').write_text('1.0.1\n', encoding='utf-8')
        release.git(root, 'add', 'VERSION')
        release.git(root, 'commit', '-q', '-m', 'prepare version and analyzed Wiki')
        plan, api = self.plan(changed=('code-base-llm-wiki',))
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('code-base-llm-wiki')
        log = journal.directory / 'readiness.log'
        log.write_text('[]\n' + json.dumps({'ok': ready}), encoding='utf-8')
        runner.command = lambda name, label, command: {'log': str(log), 'exitCode': 0}
        return runner, release.git(root, 'rev-parse', 'HEAD')

    def test_already_versioned_wiki_reuses_exact_analyzed_commit_without_empty_commit(self):
        runner, candidate = self.versioned_wiki()
        with patch.object(runner, 'command', wraps=runner.command) as command:
            result = runner.prepare('code-base-llm-wiki')
        self.assertEqual({'sha': candidate}, result)
        self.assertIn('tools/validate_release.py --tag v1.0.1', ' '.join(command.call_args.args[2]))
        self.assertEqual('', release.git(runner.tree('code-base-llm-wiki'), 'status', '--porcelain'))
        self.assertEqual(result, runner.prepare('code-base-llm-wiki'))

    def test_already_versioned_wiki_requires_ready_not_merely_zero_exit(self):
        runner, _ = self.versioned_wiki(ready=False)
        with self.assertRaisesRegex(release.ReleaseError, 'complete readiness'):
            runner.prepare('code-base-llm-wiki')
        self.assertNotIn('code-base-llm-wiki', runner.journal.state['repositories'])

    def test_already_versioned_wiki_rejects_changed_source_and_downgrade(self):
        runner, _ = self.versioned_wiki()
        (runner.tree('code-base-llm-wiki') / 'unreviewed.txt').write_text('extra')
        with self.assertRaisesRegex(release.ReleaseError, 'candidate changed'):
            runner.prepare('code-base-llm-wiki')
        runner.spec('code-base-llm-wiki')['targetVersion'] = '1.0.0'
        with self.assertRaisesRegex(release.ReleaseError, 'downgrade'):
            runner.prepare('code-base-llm-wiki')

    def published_upstream_promotion(self, snapshot_version='1.0.0', archive_version=b'1.0.0\n', repository='MergeReviewer'):
        plan, api = self.plan(changed=('WorkflowKit',))
        # Pre-explicit journals listed every checkout even when it was not selected.
        del plan['use']
        for name in set(release.SPECS) - {'WorkflowKit'}:
            plan['repositories'][name] = {'selected': False, 'candidate': self.heads[name],
                'baseline': self.heads[name], 'baselineTag': 'v1.0.0', 'dependencies': [],
                'remote': f'https://github.com/test/{name}.git'}
        journal = release.Journal(self.root / 'evidence', plan=plan)
        runner = release.Runner(journal, api)
        runner.checkout('WorkflowKit')
        root = runner.tree('WorkflowKit')
        snapshot = {'sources': {release.SPECS[name]['tool']: {
            'sourceKind': 'local-snapshot' if name == repository else 'official-release',
            'commit': self.heads[name],
            'version': snapshot_version if name == repository else '1.0.0'}
            for name in release.WORKSPACE_UPSTREAMS}, 'workspaceFiles': {}}
        release.atomic_write(root / 'resources/offline-tools/source-snapshots.json', release.encoded(snapshot))
        tool = release.SPECS[repository]['tool']
        pin = {'id': tool, 'version': '1.0.0'}
        if repository == 'ReleaseReviewer':
            pin.update(minimum_version='1.0.0', payload_sha256='0' * 64)
        release.atomic_write(root / 'scripts/build-workflow-kit.py',
            ('PINNED_SOURCES = (' + repr(pin) + ',)\n').encode('utf-8'))
        data = zip_bytes({tool + '/VERSION': archive_version})
        calls = []

        def downloads(name, version, sha, destination):
            calls.append((name, version, sha))
            self.assertEqual(repository, name)
            return {tool + '-1.0.0.zip': data}, {'sourceSha': sha}

        runner.downloads = downloads
        runner.command = lambda *args: {'exitCode': 0}
        return runner, data, calls

    def test_standalone_kit_preserves_formal_pins_and_adopts_only_explicit_release(self):
        runner, data, calls = self.published_upstream_promotion()
        root = runner.tree('WorkflowKit')
        runner.plan['repositories'] = {'WorkflowKit': runner.spec('WorkflowKit')}
        runner.plan['use'] = {}
        with self.assertRaisesRegex(release.ReleaseError, 'explicit --use'):
            runner.sync_workflowkit()
        runner.plan['use']['MergeReviewer'] = {'version': '1.0.0', 'sha': self.heads['MergeReviewer']}
        (self.workspace / 'MergeReviewer').rename(self.root / 'absent')
        runner.sync_workflowkit()
        runner.plan['use'].clear()
        runner.sync_workflowkit()
        self.assertEqual([('MergeReviewer', '1.0.0', self.heads['MergeReviewer'])], calls)
        self.assertEqual(data, (root / 'resources/offline-tools/sources/merge-reviewer-1.0.0.zip').read_bytes())

    def test_kit_notes_include_every_pinned_release_even_if_published_earlier(self):
        runner, _, _ = self.published_upstream_promotion()
        runner.prepare('WorkflowKit')
        notes = json.loads((runner.tree('WorkflowKit') / 'docs/releases/v1.0.1.json').read_bytes())
        self.assertEqual({name: self.heads[name] for name in release.WORKSPACE_UPSTREAMS}, notes['dependencies'])

    def test_new_plan_promotes_already_published_upstream_using_verified_formal_bytes(self):
        runner, data, calls = self.published_upstream_promotion()
        runner.sync_workflowkit()
        snapshot = json.loads((runner.tree('WorkflowKit') /
            'resources/offline-tools/source-snapshots.json').read_text(encoding='utf-8'))['sources']['merge-reviewer']
        self.assertEqual('official-release', snapshot['sourceKind'])
        self.assertFalse(snapshot['dirty'])
        self.assertEqual(self.heads['MergeReviewer'], snapshot['commit'])
        self.assertEqual(release.digest(data), snapshot['archiveSha256'])
        self.assertEqual(data, (runner.tree('WorkflowKit') /
            'resources/offline-tools/sources/merge-reviewer-1.0.0.zip').read_bytes())
        self.assertEqual(['MergeReviewer'], [row[0] for row in calls])
        self.assertTrue((runner.directory / 'verification/MergeReviewer-reused.json').is_file())

    def test_release_reviewer_promotion_refreshes_compatibility_identity_from_verified_files(self):
        runner, _, _ = self.published_upstream_promotion(repository='ReleaseReviewer')
        runner.sync_workflowkit()
        builder = runner.tree('WorkflowKit') / 'scripts/build-workflow-kit.py'
        namespace = {}
        exec(builder.read_text(encoding='utf-8'), namespace)
        pin = namespace['PINNED_SOURCES'][0]
        expected = release.digest(json.dumps([['VERSION', release.digest(b'1.0.0\n')]],
            ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        self.assertEqual(expected, pin['payload_sha256'])
        self.assertEqual('1.0.0', pin['minimum_version'])
        snapshot = json.loads((runner.tree('WorkflowKit') /
            'resources/offline-tools/source-snapshots.json').read_text(encoding='utf-8'))
        self.assertEqual(expected, snapshot['sources']['release-reviewer']['payloadSha256'])

    def test_newer_formal_descendant_promotes_candidate_from_the_exact_checkout(self):
        runner, _, _ = self.published_upstream_promotion()
        source = self.workspace / 'MergeReviewer'
        candidate = release.git(source, 'rev-parse', 'HEAD')
        version_file = source / 'skills/merge-reviewer/VERSION'
        version_file.write_text('1.0.1\n', encoding='utf-8', newline='\n')
        release.git(source, 'add', '--', 'skills/merge-reviewer/VERSION')
        release.git(source, 'commit', '-m', 'Formal version for the candidate')
        formal = release.git(source, 'rev-parse', 'HEAD')
        release.git(source, 'commit', '--allow-empty', '-m', 'Later checkout with identical content')
        row = runner.spec('MergeReviewer')
        row.update(candidate=release.git(source, 'rev-parse', 'HEAD'), baseline=formal, baselineTag='v1.0.1')
        path = runner.tree('WorkflowKit') / 'resources/offline-tools/source-snapshots.json'
        snapshots = json.loads(path.read_bytes())
        snapshots['sources']['merge-reviewer'].update(sourceKind='local-candidate', commit=candidate)
        path.write_bytes(release.encoded(snapshots))
        files = {'merge-reviewer-1.0.1.zip': zip_bytes({'merge-reviewer/VERSION': b'1.0.1\n'})}
        runner.downloads = Mock(side_effect=[(files, {'sourceSha': formal})])
        runner.sync_workflowkit()
        promoted = json.loads(path.read_bytes())['sources']['merge-reviewer']
        self.assertEqual(('official-release', '1.0.1', formal),
                         (promoted['sourceKind'], promoted['version'], promoted['commit']))
        self.assertEqual(formal, release.git(runner.tree('MergeReviewer'), 'rev-parse', 'HEAD'))
        runner.checkout('MergeReviewer', revision=formal)
        with self.assertRaisesRegex(release.ReleaseError, 'does not contain the pinned candidate'):
            runner.require_candidate_ancestor(source, 'MergeReviewer', formal, candidate)

    def test_reused_upstream_rejects_nonmatching_version_before_download(self):
        runner, _, calls = self.published_upstream_promotion(snapshot_version='1.0.1')
        with self.assertRaisesRegex(release.ReleaseError, 'no matching formal release'):
            runner.sync_workflowkit()
        self.assertEqual([], calls)

    def test_reused_upstream_rejects_changed_checkout_or_mismatched_archive(self):
        runner, _, calls = self.published_upstream_promotion(archive_version=b'tampered\n')
        with self.assertRaisesRegex(release.ReleaseError, 'differs from committed source'):
            runner.sync_workflowkit()
        calls.clear()
        (self.workspace / 'MergeReviewer' / 'personal.txt').write_text('changed')
        with self.assertRaisesRegex(release.ReleaseError, 'upstream source changed'):
            runner.sync_workflowkit()
        self.assertEqual([], calls)

    def test_tag_conflict_and_main_advance_prevent_remote_mutation(self):
        plan, api = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        journal.repo('MergeReviewer', releaseSha=self.heads['MergeReviewer'])
        runner = release.Runner(journal, api)
        api.tags['MergeReviewer', 'v1.0.1'] = 'a' * 40
        with self.assertRaisesRegex(release.ReleaseError, 'conflicts'):
            runner.tag('MergeReviewer')
        api.tags.clear()
        api.main['MergeReviewer'] = 'b' * 40
        with self.assertRaisesRegex(release.ReleaseError, 'main changed'):
            runner.tag('MergeReviewer')
        self.assertTrue(all(method == 'GET' for method, _, _ in api.calls))

    def test_interrupt_prevents_new_remote_mutations_and_polling(self):
        plan, api = self.plan()
        journal = release.Journal(self.root / 'evidence', plan=plan)
        journal.repo('MergeReviewer', releaseSha=self.heads['MergeReviewer'])
        runner = release.Runner(journal, api)
        before = len(api.calls)
        runner.stop_event.set()
        for action in (runner.push, runner.tag, runner.wait_ci):
            with self.subTest(action=action.__name__), self.assertRaisesRegex(release.ReleaseError, 'interrupted'):
                action('MergeReviewer')
        self.assertEqual(before, len(api.calls))

if __name__ == '__main__':
    unittest.main()

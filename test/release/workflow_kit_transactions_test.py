"""Production installer previews, trusted upgrades and owned transaction rollback."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tarfile
import unittest
from unittest import mock
import zipfile

import workflow_kit_installer_test as harness
from predecessors import fixtures, zip_assets

ROOT, ARCHIVE, MARKER = harness.ROOT, harness.ARCHIVE, harness.MARKER

TRUST = json.loads((ROOT / "resources/workflow-kit/trusted-predecessors.json").read_text(encoding="utf-8"))
installer_spec = importlib.util.spec_from_file_location("workflow_kit_predecessor_installer", harness.INSTALLER)
installer = importlib.util.module_from_spec(installer_spec)
assert installer_spec and installer_spec.loader
installer_spec.loader.exec_module(installer)

class TransactionTests(unittest.TestCase):
    # Reuse the real CLI harness without inheriting/rerunning its tests.
    execute = harness.WorkflowKitInstallerTests.execute
    install = harness.WorkflowKitInstallerTests.install
    create_group = harness.WorkflowKitInstallerTests.create_group
    snapshot = harness.WorkflowKitInstallerTests.snapshot
    status = harness.WorkflowKitInstallerTests.status

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="kit-transaction-")
        owned_root = Path(temporary.name).resolve()
        def cleanup():
            if Path(temporary.name).resolve() != owned_root:
                raise AssertionError('Test temporary root changed; preserving it.')
            # Transaction backups retain long vendor license paths.
            temporary.name = str(installer.stage_path(owned_root))
            for attempt in range(20):
                try:
                    temporary.cleanup()
                    return
                except OSError as error:
                    if os.name != 'nt' or getattr(error, 'winerror', None) not in (32, 145) or attempt == 19:
                        raise
                    time.sleep(.15)
        self.addCleanup(cleanup)
        self.root = owned_root
        self.group = self.create_group(self.root, wiki="# User Wiki\n")

    def test_interrupted_legacy_ba_setup_recovers_only_its_owned_environment(self):
        stage = self.group / ".gitlab-workspace/tool-installs" / ("kit-" + "a" * 32)
        stage.mkdir(parents=True)
        owner = {"package": installer.PACKAGE, "group_root": str(self.group)}
        (stage / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
        pending = stage / "transaction.json"
        journal = dict(owner, id=stage.name, schema="gitlab-workspace-kit-transaction/v2",
                       phase="provisioning-ba", baEnvironment=stage.name)
        pending.write_text(json.dumps(journal), encoding="utf-8")
        environment = self.group / ".gitlab-workspace/runtime/ba-verification/.venv" / stage.name
        environment.mkdir(parents=True)
        stamp = environment / ".workflow-kit-owner.json"
        stamp.write_text(json.dumps(dict(owner, transaction="other")), encoding="utf-8")
        (environment / "partial").touch()
        with self.assertRaises(installer.KitError):
            installer.recover_incomplete(self.group)
        self.assertTrue((environment / "partial").exists())
        self.assertTrue(pending.exists())
        stamp.write_text(json.dumps(dict(owner, transaction=stage.name)), encoding="utf-8")
        with mock.patch.object(installer, "_remove_owned", side_effect=PermissionError("interrupted")):
            with self.assertRaises(PermissionError):
                installer.recover_incomplete(self.group)
        self.assertFalse(environment.exists())
        self.assertTrue((stage / "ba-recovery/partial").exists())
        installer.recover_incomplete(self.group)
        self.assertFalse(stage.exists())

    def test_second_installer_cannot_provision_the_same_worktree(self):
        program = """
import runpy, sys
from pathlib import Path
from time import monotonic, sleep
lock = runpy.run_path(sys.argv[1])['KitInstallLock']
base = Path(sys.argv[2])
with lock(base / 'shared.lock'):
    (base / sys.argv[3]).touch()
    if sys.argv[3] == 'first':
        deadline = monotonic() + 10
        while not (base / 'release').exists() and monotonic() < deadline:
            sleep(0.05)
"""
        def start(name):
            return subprocess.Popen([sys.executable, "-I", "-B", "-c", program,
                                     installer.__file__, str(self.root), name], stderr=subprocess.PIPE)

        first, second = start("first"), None
        try:
            deadline = time.monotonic() + 10
            while not (self.root / "first").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue((self.root / "first").is_file())
            second = start("second")
            _, error = second.communicate(timeout=10)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn(b"KitError", error)
            self.assertFalse((self.root / "second").exists())
            (self.root / "release").touch()
            self.assertEqual(first.wait(timeout=10), 0)
        finally:
            for process in (first, second):
                if process and process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                if process and process.stderr:
                    process.stderr.close()

    @unittest.skipUnless(os.name == "nt", "Tests Windows paths longer than MAX_PATH.")
    def test_snapshot_captures_files_below_long_transaction_backup_paths(self):
        backups = Path(".gitlab-workspace/tool-installs/kit-test/backups")
        relative = backups / ("module-" + "a" * 90) / ("distribution-" + "b" * 90) / "license.txt"
        original = self.group / relative
        self.assertGreater(len(str(original)), 260)
        long_path = installer.stage_path(original)
        long_path.parent.mkdir(parents=True)
        long_path.write_bytes(b"prior license\n")
        self.assertEqual(b"prior license\n", self.snapshot(self.group)[relative.as_posix()])

    def test_interrupted_stage_publication_does_not_block_next_install(self):
        interrupt = """
import importlib.util, os, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('installer', sys.argv[1])
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
write = installer._atomic_json
def crash_before_owner(path, value):
    if path.parent.name.endswith('-preparing') and path.name == 'owner.json':
        os._exit(86)
    return write(path, value)
installer._atomic_json = crash_before_owner
installer.install(Path(sys.argv[2]), 'tar.xz', Path(sys.argv[3]), sys.argv[4], 'bundled', 'workflow-kit', sys.argv[5])
"""
        archive_sha = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
        failed = subprocess.run(
            [sys.executable, '-X', 'utf8', '-B', '-c', interrupt, str(harness.INSTALLER),
             str(ARCHIVE), str(self.group), harness.VERSION, archive_sha],
            capture_output=True, text=True, encoding='utf-8', timeout=60, check=False,
        )
        self.assertEqual(86, failed.returncode, failed.stderr)
        stages = self.group / '.gitlab-workspace/tool-installs'
        self.assertEqual([], list(stages.glob('kit-*')))
        self.assertEqual(1, len(list(stages.glob('.kit-*-preparing'))))
        self.assertFalse((self.group / MARKER).exists())
        completed, data = self.install(self.group)
        self.assertEqual(0, completed.returncode, data)
        self.assertEqual('installed', self.status(self.group)['status'])

    def test_1_2_and_1_3_predecessors_are_trusted_for_each_profile_and_bmad_mode(self):
        rows = [row for row in TRUST["packages"] if row["version"] in ("1.2.0", "1.2.1", "1.3.0", "1.3.3", "1.3.4", "1.3.5", "1.3.6")]
        self.assertEqual(28, len(rows))
        identities = set()
        for row in rows:
            with self.subTest(version=row["version"], profile=row["profile"], bmadMode=row["bmadMode"]):
                raw = {
                    "version": row["version"],
                    "profile": row["profile"],
                    "bmadMode": row["bmadMode"],
                    "installedRoot": str(self.group.resolve()),
                    "payloadSha256": row["payloadSha256"],
                    "upstream": row["upstream"],
                    "overlays": row["overlays"],
                    "skills": row["skills"],
                    "files": {**row["files"], **row["wikiFiles"]},
                }
                if row["bmadMode"] == "bundled":
                    raw["files"].update(installer.legacy_bmad_identity(raw, row))
                selected = installer.trusted_package(raw)
                self.assertEqual(row["payloadSha256"], selected["payloadSha256"])
                self.assertEqual(row["capabilities"], selected["capabilities"])
                identities.add((row["version"], row["profile"], row["bmadMode"]))
        self.assertEqual(28, len(identities))

    def test_same_version_predecessors_require_an_exact_frozen_identity(self):
        # 1.9.0 has reviewed candidate and formal identities. Keep exercising
        # the same-version fallback even when the package's current version advances.
        historical_version = '1.9.0'
        rows = [row for row in TRUST['packages'] if row['version'] == historical_version]
        groups = {}
        for row in rows:
            groups.setdefault((row['profile'], row['bmadMode']), set()).add(row['payloadSha256'])
        self.assertEqual({('group', 'bundled'), ('group', 'external'),
                          ('repository', 'bundled'), ('repository', 'external')}, set(groups))
        for identity, payloads in groups.items():
            self.assertGreaterEqual(len(payloads), 2, identity)
        with mock.patch.object(installer, 'VERSION', historical_version):
            for row in rows:
                with self.subTest(profile=row['profile'], bmadMode=row['bmadMode'], payload=row['payloadSha256']):
                    raw = {key: copy.deepcopy(row[key]) for key in
                           ('version', 'profile', 'bmadMode', 'payloadSha256', 'upstream', 'overlays', 'skills')}
                    raw.update(installedRoot=str(self.group), files={**row['files'], **row['wikiFiles']})
                    if row['bmadMode'] == 'bundled':
                        raw['files'].update(installer.legacy_bmad_identity(raw, row))
                    self.assertEqual(row['payloadSha256'], installer.trusted_package(raw)['payloadSha256'])
                    unknown = copy.deepcopy(raw)
                    unknown['payloadSha256'] = 'f' * 64
                    with self.assertRaises(installer.KitError):
                        installer.trusted_package(unknown)
                    changed = copy.deepcopy(raw)
                    changed['files'][next(iter(row['files']))] = 'e' * 64
                    with self.assertRaises(installer.KitError):
                        installer.trusted_package(changed)

    def test_1_14_1_candidate_predecessor_profiles_remain_exactly_trusted(self):
        # These hashes come from the committed candidate's four profile variants,
        # before ReleaseReviewer was updated from 0.13.0 to 0.13.1.
        expected = {
            ('group', 'bundled'): 'd8b18962bbdf076354643f67e044726a64b8168297ea7149e291274cc4b9a512',
            ('group', 'external'): 'a7a1fa4c07f93508e82bb0f81e39b0287bc7973b8f9c8f03a11d20c4c45e29d9',
            ('repository', 'bundled'): 'dd805f600956bcabcc343e3565fe6ff420f55c254cacfe07571e423c80aa2f72',
            ('repository', 'external'): '5c8c9b6dd033885d63fabfd53a71c8563ceb81df67fba6db89413829616bdc54',
        }
        rows = [row for row in TRUST['packages'] if row['version'] == '1.14.1'
                and row['upstream'].get('release-reviewer', {}).get('version') == '0.13.0'
                and row['payloadSha256'] in expected.values()]
        self.assertEqual(expected, {(row['profile'], row['bmadMode']): row['payloadSha256'] for row in rows})
        self.assertEqual(4, len(rows))
        for row in rows:
            with self.subTest(profile=row['profile'], bmadMode=row['bmadMode']):
                raw = {key: copy.deepcopy(row[key]) for key in
                       ('version', 'profile', 'bmadMode', 'payloadSha256', 'upstream', 'overlays', 'skills')}
                raw.update(installedRoot=str(self.group), files={**row['files'], **row['wikiFiles']})
                if row['bmadMode'] == 'bundled':
                    raw['files'].update(installer.legacy_bmad_identity(raw, row))
                self.assertEqual(row['payloadSha256'], installer.trusted_package(raw)['payloadSha256'])
                raw['files'][next(iter(row['files']))] = 'e' * 64
                with self.assertRaises(installer.KitError):
                    installer.trusted_package(raw)

    def test_real_predecessors_upgrade_repeat_and_rollback_from_versioned_fixtures(self):
        cases = (
            ("1.2.0", "group", "bundled"),
            ("1.2.1", "repository", "external"),
            ("1.3.0", "group", "bundled"),
            ("1.3.0", "group", "external"),
            ("1.3.0", "repository", "bundled"),
            ("1.3.0", "repository", "external"),
            ("1.3.3", "group", "bundled"),
            ("1.3.3", "group", "external"),
            ("1.3.3", "repository", "bundled"),
            ("1.3.3", "repository", "external"),
            ("1.3.4", "group", "bundled"),
            ("1.3.4", "group", "external"),
            ("1.3.4", "repository", "bundled"),
            ("1.3.4", "repository", "external"),
            ("1.3.5", "group", "bundled"),
            ("1.3.5", "group", "external"),
            ("1.3.5", "repository", "bundled"),
            ("1.3.5", "repository", "external"),
            ("1.3.6", "group", "bundled"),
            ("1.3.6", "group", "external"),
            ("1.3.6", "repository", "bundled"),
            ("1.3.6", "repository", "external"),
            ("1.5.0", "group", "bundled"),
            ("1.5.0", "group", "external"),
            ("1.5.0", "repository", "bundled"),
            ("1.5.0", "repository", "external"),
            ("1.6.0", "group", "bundled"),
            ("1.6.0", "group", "external"),
            ("1.6.0", "repository", "bundled"),
            ("1.6.0", "repository", "external"),
            ("1.8.0", "group", "bundled"),
            ("1.8.0", "group", "external"),
            ("1.8.0", "repository", "bundled"),
            ("1.8.0", "repository", "external"),
            ("1.9.0", "group", "bundled"),
            ("1.9.0", "group", "external"),
            ("1.9.0", "repository", "bundled"),
            ("1.9.0", "repository", "external"),
            ("1.11.0", "group", "bundled"),
            ("1.11.0", "group", "external"),
            ("1.11.0", "repository", "bundled"),
            ("1.11.0", "repository", "external"),
            ("1.12.2", "group", "bundled"),
            ("1.12.2", "group", "external"),
            ("1.12.2", "repository", "bundled"),
            ("1.12.2", "repository", "external"),
        )
        if tuple(map(int, harness.VERSION.split("."))) >= (1, 12, 4):
            cases += (
                ("1.12.3", "group", "bundled"),
                ("1.12.3", "group", "external"),
                ("1.12.3", "repository", "bundled"),
                ("1.12.3", "repository", "external"),
            )
        if tuple(map(int, harness.VERSION.split("."))) >= (1, 12, 5):
            cases += (
                ("1.12.4", "group", "bundled"),
                ("1.12.4", "group", "external"),
                ("1.12.4", "repository", "bundled"),
                ("1.12.4", "repository", "external"),
            )
        if tuple(map(int, harness.VERSION.split("."))) >= (1, 12, 6):
            cases += (
                ("1.12.5", "group", "bundled"),
                ("1.12.5", "group", "external"),
                ("1.12.5", "repository", "bundled"),
                ("1.12.5", "repository", "external"),
            )
        if tuple(map(int, harness.VERSION.split("."))) >= (1, 12, 7):
            cases += (
                ("1.12.6", "group", "bundled"),
                ("1.12.6", "group", "external"),
                ("1.12.6", "repository", "bundled"),
                ("1.12.6", "repository", "external"),
            )
        if tuple(map(int, harness.VERSION.split("."))) >= (1, 12, 8):
            cases += (
                ("1.12.7", "group", "bundled"),
                ("1.12.7", "group", "external"),
                ("1.12.7", "repository", "bundled"),
                ("1.12.7", "repository", "external"),
            )
        latest = tuple(dict.fromkeys(("1.12.8", "1.13.0", "1.13.1", *fixtures.index['official'])))
        selected_version = os.environ.get("WORKFLOW_KIT_TEST_PREDECESSOR_VERSION")
        if (selected_version == harness.VERSION and selected_version not in latest
                and os.environ.get("WORKFLOW_KIT_TEST_PREDECESSOR_FIXTURE")):
            latest += (selected_version,)
        cases += tuple((version, profile, mode) for version in latest
                       for profile in ("group", "repository") for mode in ("bundled", "external"))
        if selected_version:
            cases = tuple(case for case in cases if case[0] == selected_version)
            self.assertTrue(cases, f"No real predecessor cases found for {selected_version}.")
        selected_profile = os.environ.get("WORKFLOW_KIT_TEST_PREDECESSOR_PROFILE")
        if selected_profile:
            self.assertIn(selected_profile, ("group", "repository"))
            cases = tuple(case for case in cases if case[1] == selected_profile)
            self.assertTrue(cases, f"No real predecessor cases found for {selected_profile}.")
        release_zip_sha256 = hashlib.sha256(harness.RELEASE_ZIP.read_bytes()).hexdigest()
        for version, profile, bmad_mode in cases:
            with self.subTest(version=version, profile=profile, bmad_mode=bmad_mode):
                target = self.create_group(self.root / f"{version}-{profile}-{bmad_mode}", wiki="# User Wiki\n")
                prior_diagram = target / "wiki/visualizations/prior-run/diagram.html"
                prior_diagram.parent.mkdir(parents=True)
                prior_diagram.write_bytes(b"user-owned earlier visualization\n")
                if profile == "repository":
                    initialized = subprocess.run(
                        ["git", "init", "--quiet", "-b", "main", str(target)],
                        capture_output=True, text=True, encoding="utf-8", check=False,
                    )
                    self.assertEqual(0, initialized.returncode, initialized.stderr)
                if bmad_mode == "external":
                    custom = target / "_bmad/custom/external.md"
                    custom.parent.mkdir(parents=True, exist_ok=True)
                    custom.write_text("External BMAD configuration stays.\n", encoding="utf-8")

                report = target / "review-reports/previous/merge-review-prior.md"
                report.write_text("Prior review report stays.\n", encoding="utf-8")
                package, old_installer = zip_assets(version)
                self.assertTrue(package.is_file(), f"Missing predecessor package: {package}")
                self.assertTrue(old_installer.is_file(), f"Missing predecessor installer: {old_installer}")
                archive_hash = hashlib.sha256(package.read_bytes()).hexdigest()
                legacy = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(ROOT / "test/release/frozen_installer_runner.py"),
                     str(old_installer), "install", str(package), str(target),
                     version, "bundled", "--format", "zip", "--entry-root", "workflow-kit",
                     "--archive-sha256", archive_hash, "--profile", profile],
                    capture_output=True, text=True, encoding="utf-8", check=False,
                )
                self.assertEqual(0, legacy.returncode, legacy.stderr or legacy.stdout)
                legacy_manifest = json.loads((target / MARKER).read_text(encoding="utf-8"))
                self.assertEqual((version, profile, bmad_mode),
                                 (legacy_manifest["version"], legacy_manifest["profile"], legacy_manifest["bmadMode"]))
                source_wiki_version = {
                    "1.3.0": "0.7.0", "1.3.3": "0.7.1", "1.3.4": "0.7.2", "1.3.5": "0.7.2",
                    "1.3.6": "0.7.2", "1.5.0": "0.7.2", "1.6.0": "0.7.2", "1.8.0": "0.7.2",
                    "1.9.0": "0.7.2", "1.11.0": "0.7.4", "1.12.2": "0.7.5", "1.12.3": "0.7.5", "1.12.4": "0.7.5",
                    "1.12.5": "0.7.5", "1.12.6": "0.7.5", "1.12.7": "0.7.5", "1.12.8": "0.7.5",
                    "1.13.0": "0.8.0", "1.13.1": "0.8.1",
                }.get(version, "0.6.4")
                if version in fixtures.index['official'] or (version == selected_version
                        and os.environ.get('WORKFLOW_KIT_TEST_PREDECESSOR_FIXTURE')):
                    with zipfile.ZipFile(package) as archive:
                        published = json.loads(archive.read('workflow-kit/manifest.json'))
                    source_wiki_version = published['upstream']['codebase-wiki']['version']
                self.assertEqual(source_wiki_version, legacy_manifest["upstream"]["codebase-wiki"]["version"])
                if version == "1.11.0":
                    self.assertEqual("0.23.0", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                if version == "1.12.2":
                    self.assertEqual("0.24.2", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                    self.assertEqual("0.12.4", legacy_manifest["upstream"]["release-reviewer"]["version"])
                if version == "1.12.3":
                    self.assertEqual("0.24.3", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                    self.assertEqual("0.12.5", legacy_manifest["upstream"]["release-reviewer"]["version"])
                if version == "1.12.4":
                    self.assertEqual("0.25.0", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                    self.assertEqual("0.12.5", legacy_manifest["upstream"]["release-reviewer"]["version"])
                if version == "1.12.5":
                    self.assertEqual("0.26.1", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                    self.assertEqual("0.12.6", legacy_manifest["upstream"]["release-reviewer"]["version"])
                if version == "1.12.6":
                    self.assertEqual("0.26.1", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                    self.assertEqual("0.12.7", legacy_manifest["upstream"]["release-reviewer"]["version"])
                if version == "1.12.7":
                    self.assertEqual("0.26.1", legacy_manifest["upstream"]["merge-reviewer"]["version"])
                    self.assertEqual("0.12.8", legacy_manifest["upstream"]["release-reviewer"]["version"])
                if version == harness.VERSION:
                    current_payload = installer.PROFILE_MANIFESTS[profile]
                    if bmad_mode == "external":
                        current_payload = current_payload["variants"]["external"]
                    same_payload = legacy_manifest["payloadSha256"] == current_payload["payloadSha256"]
                    before_status = self.status(target, expected_version=version)
                    self.assertEqual("installed" if same_payload else "update-available", before_status["status"])
                    self.assertEqual("verified", before_status["integrity"])
                custom = target / "_bmad/custom/user-choice.md"
                if bmad_mode == "bundled":
                    custom.parent.mkdir(parents=True, exist_ok=True)
                    custom.write_text("User BMAD custom content stays.\n", encoding="utf-8")
                user_paths = [target / 'AGENTS.md', target / '.gitignore']
                repo = target if profile == 'repository' else target / 'Preserved Repo'
                def git(*arguments):
                    return subprocess.check_output(['git', '--no-optional-locks', '-C', str(repo), *arguments])
                if version in latest:
                    if profile == 'group':
                        repo.mkdir()
                        git('init', '--quiet', '-b', 'main')
                    source = repo / 'local.py'
                    source.write_bytes(b'value = "committed"\n')
                    git('add', '--', source.name)
                    git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                        'commit', '--quiet', '--no-gpg-sign', '-m', 'Preserve repository history')
                    source.write_bytes(b'value = "staged"\n')
                    git('add', '--', source.name)
                    source.write_bytes(b'value = "uncommitted"\n')
                    user_paths.extend((repo / '.git/HEAD', repo / '.git/index', source))
                    before_refs = git('show-ref', '--head')
                with (target / '.gitignore').open('ab') as stream:
                    stream.write(b'\n# User ignore rules\n/my-private-build/\n')
                if version == '1.15.0':
                    self.assertIn('commit-reviewer', legacy_manifest['skills'])
                    self.assertIn('ba-verification', legacy_manifest['capabilities'])
                    for name in ('.commit-reviewer-runtime/old/snapshot.json', 'wiki/analysis/notes.md',
                                 '.notebooklm/personal.txt', 'notebooklm.toml',
                                 '.gitlab-workspace/runtime/ba-verification/jobs/previous/result.json'):
                        path = target / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(b'user-owned content\n')
                        user_paths.append(path)
                preserved = {path: path.read_bytes() for path in user_paths}
                if version in ('1.8.0', '1.9.0', '1.12.4', '1.12.5', '1.12.6', '1.12.7', harness.VERSION):
                    for name in ('routing/merge-reviewer/prior.json', 'sessions/prior/draft.json', 'jobs/prior.json'):
                        path = target / '.review-runtime' / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(b'{"historical":"preserve without rewriting"}\n')
                audit = {path.relative_to(target).as_posix(): path.read_bytes()
                         for path in (target / '.review-runtime').rglob('*.json')}
                previous = self.snapshot(target)

                if version == '1.9.0':
                    environment = {**os.environ, 'GITLAB_WORKSPACE_KIT_TESTING': '1',
                                   'GITLAB_WORKSPACE_KIT_TEST_FAIL_AFTER': 'last'}
                    failed, failure = self.install(target, profile=profile, env=environment)
                    self.assertNotEqual(0, failed.returncode, failure)
                    self.assertEqual(previous, self.snapshot(target))

                upgraded, data = self.install(target, archive=harness.RELEASE_ZIP, archive_format="zip", profile=profile)
                self.assertEqual(0, upgraded.returncode, upgraded.stderr or upgraded.stdout)
                self.assertEqual(harness.VERSION, data["version"])
                self.assertEqual(bmad_mode, data["bmadMode"])
                status = self.status(target)
                self.assertEqual("installed", status.get("status"), status)
                installed_marker = (target / MARKER).read_bytes()
                self.assertEqual(hashlib.sha256(installed_marker).hexdigest(), status["installedManifestSha256"])
                self.assertEqual(release_zip_sha256, json.loads(installed_marker)["archiveSha256"])
                self.assertEqual(harness.CURRENT_SOURCES["codebase-wiki"]["version"], status["upstreamVersions"]["codebase-wiki"])
                self.assertEqual(harness.CURRENT_SOURCES["merge-reviewer"]["version"],
                                 status["upstreamVersions"]["merge-reviewer"])
                self.assertEqual(harness.CURRENT_SOURCES["release-reviewer"]["version"], status["upstreamVersions"]["release-reviewer"])
                harness.assert_retired_tools_absent(self, target, status)
                self.assertIn("visualize", status["capabilities"])
                self.assertNotIn("model-routing", status["capabilities"])
                self.assertNotIn('syntax-context', status['capabilities'])
                self.assertFalse((target / '.agents/gitlab-workspace-kit/scripts/syntax-context').exists())
                self.assertFalse((target / '.agents/gitlab-workspace-kit/references/syntax-context.md').exists())
                for tool in ('merge-reviewer', 'release-reviewer'):
                    self.assertFalse((target / '.agents/skills' / tool / 'scripts/_workflow_kit_syntax.py').exists())
                self.assertFalse((target / '.agents/skills/model-routing').exists())
                self.assertEqual(audit, {path.relative_to(target).as_posix(): path.read_bytes()
                                        for path in (target / '.review-runtime').rglob('*.json')})
                self.assertEqual(b"user-owned earlier visualization\n", prior_diagram.read_bytes())
                self.assertEqual("Prior review report stays.\n", report.read_text(encoding="utf-8"))
                for path, contents in preserved.items():
                    if path == target / 'AGENTS.md':
                        self.assertIn('Keep this user text.\n', path.read_text(encoding='utf-8'))
                    elif path == target / '.gitignore':
                        self.assertIn(b'# User ignore rules\n/my-private-build/\n', path.read_bytes())
                    else:
                        self.assertEqual(contents, path.read_bytes(), path)
                if version in latest:
                    self.assertEqual(before_refs, git('show-ref', '--head'))
                if bmad_mode == "bundled":
                    self.assertEqual("User BMAD custom content stays.\n", custom.read_text(encoding="utf-8"))
                if bmad_mode == "external":
                    self.assertEqual("External BMAD configuration stays.\n",
                                     (target / "_bmad/custom/external.md").read_text(encoding="utf-8"))

                after_upgrade = self.snapshot(target)
                repeated, repeated_data = self.install(target, archive=harness.RELEASE_ZIP, archive_format="zip", profile=profile)
                self.assertEqual(0, repeated.returncode, repeated.stderr or repeated.stdout)
                self.assertFalse(repeated_data["applied"])
                self.assertEqual("unchanged", repeated_data["status"])
                self.assertEqual(after_upgrade, self.snapshot(target))

                rolled_back, rollback_data = self.execute("rollback", target, data["transaction"])
                self.assertEqual(0, rolled_back.returncode, rollback_data)
                self.assertEqual(previous, self.snapshot(target))
                if version in latest:
                    self.assertEqual(before_refs, git('show-ref', '--head'))
                restored = self.status(target, expected_version=version)
                self.assertEqual(version, restored["version"])
                self.assertEqual(source_wiki_version, restored["upstreamVersions"]["codebase-wiki"])
                if version == "1.11.0":
                    self.assertEqual("0.23.0", restored["upstreamVersions"]["merge-reviewer"])
                self.assertEqual("# User Wiki\n", (target / "wiki/index.md").read_text(encoding="utf-8"))
                self.assertEqual("Prior review report stays.\n", report.read_text(encoding="utf-8"))
                if bmad_mode == "bundled":
                    self.assertEqual("User BMAD custom content stays.\n", custom.read_text(encoding="utf-8"))
                if bmad_mode == "external":
                    self.assertEqual("External BMAD configuration stays.\n",
                                     (target / "_bmad/custom/external.md").read_text(encoding="utf-8"))

    def test_retired_engine_modifications_and_unowned_files_block_upgrade(self):
        package, old_installer = zip_assets('1.9.0')
        for profile in ('group', 'repository'):
            for mutation in ('modified', 'unowned'):
                with self.subTest(profile=profile, mutation=mutation):
                    target = self.create_group(self.root / (profile + '-' + mutation))
                    if profile == 'repository':
                        subprocess.run(['git', 'init', '-q', '-b', 'main', str(target)], check=True, capture_output=True)
                    custom = target / '_bmad/custom/external.md'
                    custom.parent.mkdir(parents=True)
                    custom.write_text('Keep external BMAD.\n', encoding='utf-8')
                    legacy = subprocess.run([sys.executable, '-X', 'utf8', '-B',
                        str(ROOT / 'test/release/frozen_installer_runner.py'), str(old_installer),
                        'install', str(package), str(target), '1.9.0', 'bundled', '--format', 'zip',
                        '--entry-root', 'workflow-kit', '--archive-sha256', hashlib.sha256(package.read_bytes()).hexdigest(),
                        '--profile', profile], capture_output=True, text=True, encoding='utf-8', check=False)
                    self.assertEqual(0, legacy.returncode, legacy.stdout + legacy.stderr)
                    directory = target / '.agents/gitlab-workspace-kit/scripts/syntax-context'
                    path = directory / ('engine.py' if mutation == 'modified' else 'personal.md')
                    path.write_bytes((path.read_bytes() if path.exists() else b'') + b'\nUser customization.\n')
                    before = self.snapshot(target)
                    upgraded, data = self.install(target, profile=profile)
                    self.assertNotEqual(0, upgraded.returncode, data)
                    self.assertIn('modified or unowned', str(data))
                    self.assertEqual(before, self.snapshot(target))

    def test_user_modified_retired_router_is_preserved_and_upgrade_is_rejected(self):
        self.assert_retired_edit_preserved('1.8.0', '.agents/skills/model-routing/references/execution.md')

    def test_retired_commit_reviewer_with_edits_or_user_files_blocks_upgrade(self):
        for name in ('SKILL.md', 'personal.txt'):
            with self.subTest(name=name):
                self.assert_retired_edit_preserved('1.15.0', '.agents/skills/commit-reviewer/' + name)

    def assert_retired_edit_preserved(self, version, relative):
        package, old_installer = zip_assets(version)
        target = self.create_group(self.root / Path(relative).stem)
        legacy = subprocess.run([sys.executable, '-X', 'utf8', '-B',
            str(ROOT / 'test/release/frozen_installer_runner.py'), str(old_installer), 'install', str(package),
            str(target), version, 'bundled', '--format', 'zip', '--entry-root', 'workflow-kit',
            '--archive-sha256', hashlib.sha256(package.read_bytes()).hexdigest(), '--profile', 'group'],
            capture_output=True, text=True, encoding='utf-8', check=False)
        self.assertEqual(0, legacy.returncode, legacy.stdout + legacy.stderr)
        modified = target / relative
        with modified.open('ab') as stream:
            stream.write(b'\nUser-owned customization.\n')
        before = self.snapshot(target)
        upgraded, data = self.install(target)
        self.assertNotEqual(0, upgraded.returncode, data)
        self.assertEqual(before, self.snapshot(target))

    def test_1_8_native_review_resume_survives_router_retirement(self):
        package, old_installer = zip_assets('1.8.0')
        for profile in ('group', 'repository'):
            with self.subTest(profile=profile):
                target = self.create_group(self.root / ('native-' + profile))
                custom = target / '_bmad/custom/user.md'; custom.parent.mkdir(parents=True)
                custom.write_text('External BMAD stays.\n', encoding='utf-8')
                repo = target / 'service' if profile == 'group' else target
                repo.mkdir(exist_ok=True)
                def git(*arguments):
                    result = subprocess.run(['git', '-C', str(repo), *arguments], capture_output=True,
                                            text=True, encoding='utf-8', check=False)
                    self.assertEqual(0, result.returncode, result.stderr)
                git('init', '-q', '-b', 'main')
                for key, value in (('user.name', 'Native upgrade'), ('user.email', 'fixture@example.invalid'),
                                   ('core.longpaths', 'true'), ('core.autocrlf', 'false'), ('commit.gpgsign', 'false')):
                    git('config', key, value)
                (repo / 'app.py').write_text('value = 1\n', encoding='utf-8')
                git('add', 'app.py'); git('commit', '-qm', 'base'); git('switch', '-qc', 'feature')
                (repo / 'app.py').write_text('value = 2\n', encoding='utf-8')
                git('add', 'app.py'); git('commit', '-qm', 'head')
                installed = subprocess.run([sys.executable, '-X', 'utf8', '-B',
                    str(ROOT / 'test/release/frozen_installer_runner.py'), str(old_installer), 'install', str(package),
                    str(target), '1.8.0', 'bundled', '--format', 'zip', '--entry-root', 'workflow-kit',
                    '--archive-sha256', hashlib.sha256(package.read_bytes()).hexdigest(), '--profile', profile],
                    capture_output=True, text=True, encoding='utf-8', check=False)
                self.assertEqual(0, installed.returncode, installed.stdout + installed.stderr)
                runtime, identifier = self.root / ('native-runtime-' + profile), 'f' * 32
                runner = target / '.agents/gitlab-workspace-kit/run.py'
                helper = target / '.agents/skills/merge-reviewer/scripts/review_session.py'
                def native(action, *arguments):
                    result = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(runner), '--',
                        sys.executable, '-X', 'utf8', '-B', str(helper), action, *map(str, arguments)],
                        cwd=repo, capture_output=True, text=True, encoding='utf-8', check=False, timeout=90)
                    self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                    return json.loads(result.stdout)
                arguments = ['--workspace', target, '--project', repo, '--base', 'main', '--head', 'feature',
                             '--runtime-root', runtime, '--request-id', identifier, '--draft-format', 'compact', '--no-fetch']
                started = native('start', *arguments); context = Path(started['context_dir'])
                operations = [{'id': 'read-before-upgrade', 'op': 'read', 'repo': started['selected_repo'],
                               'source': 'head', 'path': 'app.py'}]
                requests = context / 'prior-operations.json'; requests.write_text(json.dumps(operations), encoding='utf-8')
                first = native('step', '--runtime-root', runtime, '--request-id', identifier, '--requests-file', requests)
                self.assertTrue(first['complete'])
                job_path = runtime / 'jobs' / (identifier + '.json')
                prior_job = json.loads(job_path.read_text(encoding='utf-8'))
                draft = (context / 'draft.json').read_bytes()
                manifest = json.loads((context / 'manifest.json').read_text(encoding='utf-8'))
                route = runtime / 'routing/merge-reviewer' / (identifier + '.json')
                route.parent.mkdir(parents=True)
                route.write_bytes(b'{"historical":"read-only route audit"}\n')
                routing_bytes = route.read_bytes()
                upgraded, data = self.install(target, profile=profile)
                self.assertEqual(0, upgraded.returncode, data)
                resumed = native('start', *arguments)
                self.assertEqual(started['context_dir'], resumed['context_dir'])
                self.assertEqual(draft, (context / 'draft.json').read_bytes())
                resumed_job = json.loads(job_path.read_text(encoding='utf-8'))
                self.assertEqual(prior_job['input_digest'], resumed_job['input_digest'])
                self.assertEqual(prior_job['started_at'], resumed_job['started_at'])
                resumed_manifest = json.loads((context / 'manifest.json').read_text(encoding='utf-8'))
                self.assertEqual({row['id']: row['sources'] for row in manifest['repositories']},
                                 {row['id']: row['sources'] for row in resumed_manifest['repositories']})
                self.assertEqual(manifest['operations'], resumed_manifest['operations'])
                replayed = native('step', '--runtime-root', runtime, '--request-id', identifier, '--requests-file', requests)
                self.assertTrue(replayed['operations'][0]['reused'])
                self.assertEqual(first['operations'][0]['result'], replayed['operations'][0]['result'])
                self.assertEqual(routing_bytes, route.read_bytes())
                self.assertFalse((target / '.agents/skills/model-routing').exists())
                self.assertEqual(1, len(list((runtime / 'jobs').glob('*.json'))))
                native('cancel', '--runtime-root', runtime, '--request-id', identifier)

    def preview(self):
        return self.execute("install", ARCHIVE, self.group, harness.VERSION, "bundled",
            "--format", "tar.xz", "--entry-root", "workflow-kit",
            "--archive-sha256", hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(), "--dry-run")

    def apply(self):
        result, data = self.install(self.group)
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        return data

    def test_dry_run_leaves_group_bytes_and_directories_unchanged(self):
        before = self.snapshot(self.group)
        directories = {p.relative_to(self.group).as_posix() for p in self.group.rglob("*") if p.is_dir()}
        result, data = self.preview()
        self.assertEqual(0, result.returncode, data)
        self.assertFalse(data["applied"])
        self.assertEqual("ready", data["status"])
        self.assertTrue(data["changed_paths"])
        self.assertEqual(before, self.snapshot(self.group))
        self.assertEqual(directories, {p.relative_to(self.group).as_posix() for p in self.group.rglob("*") if p.is_dir()})

    def test_repeated_install_is_byte_identical_and_keeps_original_journal(self):
        first = self.apply()
        before = self.snapshot(self.group)
        second = self.apply()
        self.assertFalse(second["applied"])
        self.assertEqual("unchanged", second["status"])
        self.assertEqual([], second["changed_paths"])
        self.assertEqual(before, self.snapshot(self.group))
        self.assertTrue((self.group / first["transaction"]).is_file())

    def test_fresh_rollback_preserves_user_files(self):
        before = self.snapshot(self.group)
        installed = self.apply()
        result, data = self.execute("rollback", self.group, installed["transaction"])
        self.assertEqual(0, result.returncode, data)
        self.assertEqual(before, self.snapshot(self.group))
        result, _ = self.execute("rollback", self.group, installed["transaction"])
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(before, self.snapshot(self.group))

    def test_unknown_predecessor_rejected_even_with_self_consistent_file_hashes(self):
        self.apply()
        path = self.group / MARKER
        marker = json.loads(path.read_text(encoding="utf-8"))
        for mutation in ({"payloadSha256": "0" * 64}, {"workspaceContract": 1, "payloadSha256": "0" * 64},
                         {"local_update": {"schema": "workflow-overlay-install/v1", "version": "unknown"}}):
            value = {**marker, **mutation}
            path.write_text(json.dumps(value), encoding="utf-8")
            before = self.snapshot(self.group)
            result, _ = self.install(self.group)
            self.assertNotEqual(0, result.returncode)
            self.assertEqual(before, self.snapshot(self.group))

    def test_self_rehashed_profile_is_not_a_trusted_predecessor(self):
        self.apply()
        relative = ".agents/gitlab-workspace-kit/profile.md"
        target = self.group / relative
        target.write_bytes(target.read_bytes() + b"unreviewed profile\n")
        path = self.group / MARKER
        marker = json.loads(path.read_text(encoding="utf-8"))
        marker["files"][relative] = hashlib.sha256(target.read_bytes()).hexdigest()
        path.write_text(json.dumps(marker), encoding="utf-8")
        before = self.snapshot(self.group)
        result, _ = self.install(self.group)
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(before, self.snapshot(self.group))

    def test_rollback_rejects_later_edits_before_changing_any_file(self):
        installed = self.apply()
        target = self.group / "AGENTS.md"
        target.write_text(target.read_text(encoding="utf-8") + "Later user decision\n", encoding="utf-8")
        before = self.snapshot(self.group)
        result, _ = self.execute("rollback", self.group, installed["transaction"])
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(before, self.snapshot(self.group))

    def test_interrupted_recovery_checks_identity_and_all_edits_before_restoring(self):
        environment = {**os.environ, "GITLAB_WORKSPACE_KIT_TESTING": "1", "GITLAB_WORKSPACE_KIT_TEST_CRASH_AFTER": "4"}
        result, _ = self.install(self.group, env=environment)
        self.assertEqual(86, result.returncode)
        path = next((self.group / ".gitlab-workspace/tool-installs").glob("kit-*/transaction.json"))
        journal = json.loads(path.read_text(encoding="utf-8"))
        journal["id"] = "kit-" + "0" * 32
        path.write_text(json.dumps(journal), encoding="utf-8")
        before = self.snapshot(self.group)
        self.assertEqual("error", self.status(self.group)["status"])
        self.assertEqual({p: hashlib.sha256(v).hexdigest() for p, v in before.items()},
                         {p: hashlib.sha256(v).hexdigest() for p, v in self.snapshot(self.group).items()})
        journal["id"] = path.parent.name
        path.write_text(json.dumps(journal), encoding="utf-8")
        # Crash injection counts actual operations; installed Skill ordering can
        # change when the reviewed bundle gains tools. Tamper with a protected
        # entry point that the interrupted transaction really wrote.
        written = sorted(relative for relative in journal["installed_manifest"]["files"]
                         if relative.startswith(".agents/skills/") and relative.endswith("/SKILL.md")
                         and (self.group / relative).is_file())
        self.assertTrue(written, "The interrupted install must have written a protected Skill entry point")
        target = self.group / written[0]
        original = target.read_bytes()
        target.write_bytes(original + b"later edit\n")
        before = self.snapshot(self.group)
        self.assertEqual("error", self.status(self.group)["status"])
        self.assertEqual({p: hashlib.sha256(v).hexdigest() for p, v in before.items()},
                         {p: hashlib.sha256(v).hexdigest() for p, v in self.snapshot(self.group).items()})
        target.write_bytes(original)
        self.assertEqual("error", self.status(self.group)["status"])
        result, _ = self.install(self.group)
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        self.assertEqual("installed", self.status(self.group)["status"])

    def test_changed_archive_rejected_even_when_caller_rehashes_it(self):
        from workflow_kit_installer_test import RELEASE_ZIP
        archive = self.root / "changed.zip"
        with zipfile.ZipFile(RELEASE_ZIP) as source, zipfile.ZipFile(archive, "w") as target:
            for info in source.infolist():
                raw = source.read(info)
                if info.filename.endswith("/merge-reviewer/SKILL.md"):
                    raw += b"changed source\n"
                target.writestr(info, raw)
        before = self.snapshot(self.group)
        result, _ = self.install(self.group, archive=archive, archive_format="zip")
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(before, self.snapshot(self.group))

    def test_windows_checkout_and_git_archive_have_identical_bundle_digests(self):
        source = self.root / "source"
        source.mkdir()
        paths = [ROOT / p for p in (".gitattributes", "VERSION", "README.md", "scripts/build-workflow-kit.py",
                                    "resources/workflow-kit-installer.py")]
        paths.extend(p for p in (ROOT / "resources/workflow-kit").rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
        paths.extend(p for p in (ROOT / "resources/bmad").rglob("*") if p.is_file())
        sources = {record['filename'] for record in harness.CURRENT_SOURCES.values()}
        bmad_provenance = json.loads((ROOT / "resources/bmad/source.json").read_text(encoding="utf-8"))
        sources.add(bmad_provenance["officialArchive"])
        paths.extend(ROOT / 'resources/offline-tools/sources' / name for name in sorted(sources))
        paths.extend((ROOT / "scripts/workflow-kit-sources.py", ROOT / "resources/offline-tools/source-snapshots.json"))
        for path in paths:
            target = source / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)

        def git(*args):
            result = subprocess.run(["git", *map(str, args)], capture_output=True, check=False)
            self.assertEqual(0, result.returncode, result.stderr.decode("utf-8", errors="replace"))
        git("init", source)
        git("-C", source, "config", "user.name", "Fixture")
        git("-C", source, "config", "user.email", "fixture@example.invalid")
        git("-C", source, "config", "core.autocrlf", "true")
        git("-C", source, "add", ".")
        git("-C", source, "commit", "-m", "frozen build inputs")
        checkout = self.root / "Windows checkout"
        git("-c", "core.autocrlf=true", "clone", "--no-hardlinks", source, checkout)
        archive = self.root / "source.zip"
        git("-C", source, "archive", "--format=zip", "--output=" + str(archive), "HEAD")
        exported = self.root / "Git archive"
        exported.mkdir()
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                target = exported / info.filename
                self.assertTrue(target.resolve().is_relative_to(exported))
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.read(info))
        expected = json.loads((ROOT / "resources/offline-tools/manifest.json").read_text(encoding="utf-8"))
        for tree in (checkout, exported):
            tracked_installer = tree / 'resources/workflow-kit-installer.py'
            before = tracked_installer.read_bytes(), tracked_installer.stat().st_mtime_ns
            result = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/build-workflow-kit.py"],
                                    cwd=tree, capture_output=True, text=True, encoding="utf-8", check=False)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            actual = json.loads((tree / "resources/offline-tools/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(expected["payloadSha256"], actual["payloadSha256"])
            self.assertEqual(expected["archiveSha256"], actual["archiveSha256"])
            self.assertEqual(expected["releaseZipSha256"], actual["releaseZipSha256"])
            self.assertEqual(before, (tracked_installer.read_bytes(), tracked_installer.stat().st_mtime_ns))

if __name__ == "__main__":
    unittest.main(verbosity=2)

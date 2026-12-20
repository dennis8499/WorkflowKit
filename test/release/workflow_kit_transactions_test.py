"""Production installer previews, current installs and owned transaction rollback."""
from __future__ import annotations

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

ROOT, ARCHIVE, MARKER = harness.ROOT, harness.ARCHIVE, harness.MARKER

installer_spec = importlib.util.spec_from_file_location("workflow_kit_current_installer", harness.INSTALLER)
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

    def test_legacy_install_requires_manual_migration_without_changing_managed_files(self):
        self.apply()
        marker_path = self.group / MARKER
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        marker["version"] = "2.2.0"
        marker_path.write_text(json.dumps(marker), encoding="utf-8")
        before = self.snapshot(self.group)

        result, data = self.install(self.group)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("cannot be upgraded directly", str(data))
        self.assertEqual(before, self.snapshot(self.group))

        status = self.status(self.group, expected_version=harness.VERSION)
        self.assertEqual(("error", "unknown-package-identity"), (status["status"], status["errorCode"]))
        self.assertIn("migrate user data manually", status["message"])

    def test_unknown_current_identity_rejected_even_with_self_consistent_file_hashes(self):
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

    def test_self_rehashed_profile_is_not_a_trusted_current_identity(self):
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

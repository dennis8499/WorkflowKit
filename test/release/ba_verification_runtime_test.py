"""Regressions for workbench BA environment integrity and fallback."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch
import zipfile

from predecessors import fixtures

HELPER = Path(__file__).resolve().parents[2] / "resources/workflow-kit/common/scripts/ba-verification.py"

KIT_ROOT = Path(__file__).resolve().parents[2]
VERSION = (KIT_ROOT / 'VERSION').read_text(encoding='utf-8').strip()
spec = importlib.util.spec_from_file_location("kit_ba_verification", HELPER)
ba = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ba)
installer_spec = importlib.util.spec_from_file_location("ba_kit_installer", KIT_ROOT / "dist" / f"workflowkit-installer-{VERSION}.py")
installer = importlib.util.module_from_spec(installer_spec)
installer_spec.loader.exec_module(installer)


class BaVerificationRuntimeTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix="ba-kit-")
        self.root = Path(fixture.name).resolve()
        def cleanup():
            self.assertEqual(Path(fixture.name).resolve(), self.root)
            fixture.name = str(installer.stage_path(self.root))
            for attempt in range(20):
                try:
                    fixture.cleanup()
                    return
                except OSError as error:
                    if os.name != "nt" or getattr(error, "winerror", None) not in (32, 145) or attempt == 19:
                        raise
                    sleep(.15)
        self.addCleanup(cleanup)
        self.runtime = self.root / "runtime"
        self.job = self.root / "host"
        self.job.mkdir()
        self.authorization = b"x" * 32
        self.key = "a" * 64

    def fake_ready(self):
        environment = self.runtime / ".venv" / ("kit-" + "a" * 32)
        executable = environment / "Scripts/python.exe"
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b"fixture interpreter")
        fingerprint = ba._environment_digest(environment, lambda: False)
        return environment, executable, {
            "schema": ba.ENVIRONMENT_SCHEMA, "environment": environment.name, "sha256": fingerprint,
            "identity": self.key, "signature": ba._signature(environment, self.authorization, self.key, fingerprint)
        }

    def install(self, *, with_ba=True):
        version = (KIT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        archive = KIT_ROOT / "dist" / f"gitlab-workspace-kit-{version}.zip"
        return installer.install(archive, "zip", self.root, version, "bundled", "workflow-kit",
                                 installer.digest_file(archive),
                                 ba_authorization=self.authorization if with_ba else None)

    def ba_tools(self, build, check=None):
        helper = {"check_platform": lambda: None, "build_environment": build,
                  "check_environment": check or self.unavailable_environment}
        return patch.object(installer, "_ba_tools", return_value=(helper, None))

    @staticmethod
    def unavailable_environment(*_arguments):
        raise ValueError("existing environment does not match")

    @staticmethod
    def healthy_environment(_assets, _runtime, environment, *_arguments):
        (environment / "ready-wheel").write_text("test-only wheel", encoding="utf-8")
        return {"environment": environment.name}, {
            "environment": environment.name, "status": "ready", "reused": False,
            "versions": {"z3": "test", "hypothesis": "test", "crosshair": "test"}
        }

    def assert_no_candidate(self):
        generations = self.root / installer.BA_RUNTIME / ".venv"
        self.assertEqual(list(generations.glob("kit-*")), [])
        self.assertEqual(list((self.root / ".gitlab-workspace/tool-installs").glob("kit-*")), [])
        self.assertFalse((self.root / installer.MARKER).exists())

    def test_missing_wheel_rolls_back_fresh_install(self):
        def missing_wheel(_assets, _runtime, environment, *_arguments):
            (environment / "partial").touch()
            raise ValueError("locked wheel not found")
        with self.ba_tools(missing_wheel), self.assertRaisesRegex(installer.KitError, "locked wheel not found"):
            self.install()
        self.assert_no_candidate()
        self.assertFalse((self.root / ".agents").exists())

    def test_failed_health_and_interrupted_apply_keep_previous_ready_install(self):
        with self.ba_tools(self.healthy_environment):
            first = self.install()
        marker = self.root / installer.MARKER
        prior = marker.read_bytes()
        wiki = self.root / "wiki/overview.md"
        previous_wiki = wiki.read_bytes()
        runtime = self.root / installer.BA_RUNTIME / ".venv"
        previous_env = runtime / first["baRuntime"]["environment"]
        def unhealthy(*_arguments):
            raise ValueError("CrossHair smoke failed")
        with self.ba_tools(unhealthy), self.assertRaisesRegex(installer.KitError, "CrossHair smoke failed"):
            self.install()
        self.assertEqual(marker.read_bytes(), prior)
        self.assertEqual(list(runtime.iterdir()), [previous_env])

        def interrupt_after_apply(count, total):
            if count == total:
                raise SystemExit(86)
        with self.ba_tools(self.healthy_environment), patch.object(installer, "_test_after_apply", interrupt_after_apply):
            with self.assertRaises(SystemExit):
                self.install()
        self.assertNotEqual(marker.read_bytes(), prior)
        self.assertEqual(installer.inspect_status(self.root, first["version"])["status"], "error")
        installer.recover_incomplete(self.root)
        self.assertEqual(marker.read_bytes(), prior)
        self.assertEqual(wiki.read_bytes(), previous_wiki)
        self.assertEqual(list(runtime.iterdir()), [previous_env])
        self.assertEqual((previous_env / "ready-wheel").read_text(encoding="utf-8"), "test-only wheel")

    def test_interrupted_provisioning_survives_legacy_recovery_and_retries(self):
        def stop_during_pip(_assets, _runtime, environment, *_arguments):
            (environment / "partial").touch()
            raise SystemExit(86)
        with self.ba_tools(stop_during_pip), self.assertRaises(SystemExit):
            self.install()
        stage, = (self.root / ".gitlab-workspace/tool-installs").glob("kit-*")
        pending = stage / "transaction.json"
        environment = self.root / installer.BA_RUNTIME / ".venv" / stage.name
        self.assertEqual(json.loads(pending.read_bytes())["schema"], installer.BA_PENDING_SCHEMA)
        self.assertTrue((environment / "partial").is_file())
        historical = runpy.run_path(str(fixtures.historical("1.12.7", "installer.py")))
        with self.assertRaises(historical["KitError"]):
            historical["_recover_incomplete_locked"](self.root)
        self.assertTrue(pending.is_file())
        self.assertTrue(environment.is_dir())
        remove = installer._remove_owned
        def interrupt_cleanup(path):
            if path.name == "ba-recovery":
                (path / ".workflow-kit-owner.json").unlink()
                raise PermissionError("cleanup interrupted")
            return remove(path)
        with patch.object(installer, "_remove_owned", interrupt_cleanup), self.assertRaisesRegex(PermissionError, "cleanup interrupted"):
            installer.recover_incomplete(self.root)
        self.assertFalse(environment.exists())
        self.assertTrue(pending.is_file())
        self.assertTrue((stage / "ba-recovery/partial").is_file())
        installer.recover_incomplete(self.root)
        self.assert_no_candidate()

    def test_ready_same_version_reuses_generation_after_committed_cleanup_warning(self):
        remove = installer._remove_owned
        def fail_cleanup(path):
            if path.name == "candidate":
                raise PermissionError("temporary directory in use")
            return remove(path)
        with self.ba_tools(self.healthy_environment), patch.object(installer, "_remove_owned", fail_cleanup):
            first = self.install()
        self.assertEqual(first["status"], "installed")
        self.assertTrue(any("清理" in warning for warning in first["warnings"]))
        status = installer.inspect_status(self.root, first["version"])
        self.assertEqual(status["integrity"], "verified")
        marker = self.root / installer.MARKER
        prior = marker.read_bytes()
        def check(*_arguments):
            return {**first["baRuntime"], "reused": True}
        with self.ba_tools(lambda *_args: self.fail("valid environment should be reused"), check):
            repeated = self.install()
            verified = installer.verify_ba_install(self.root, first["version"], "group", "bundled",
                                                   json.loads(prior)["archiveSha256"], self.authorization)
        self.assertEqual(repeated["status"], "unchanged")
        self.assertTrue(repeated["baRuntime"]["reused"])
        self.assertEqual(verified["baRuntime"], repeated["baRuntime"])
        self.assertEqual(marker.read_bytes(), prior)

    def test_receipt_checks_host_authorization_identity_and_file_drift_before_reuse(self):
        environment, executable, ready = self.fake_ready()
        self.assertEqual(ba._ready(self.runtime, self.key, self.authorization, lambda: False, ready), environment)
        with self.assertRaisesRegex(ValueError, "workbench integrity receipt"):
            ba._ready(self.runtime, self.key, b"y" * 32, lambda: False, ready)
        changed_identity = "b" * 64
        with self.assertRaisesRegex(ValueError, "workbench integrity receipt"):
            ba._ready(self.runtime, changed_identity, self.authorization, lambda: False,
                      {**ready, "identity": changed_identity})
        executable.write_bytes(b"changed fixture interpreter")
        with self.assertRaisesRegex(ValueError, "files changed"):
            ba._ready(self.runtime, self.key, self.authorization, lambda: False, ready)

    def test_identity_changes_with_python_abi_and_wheel_lock(self):
        requirements = self.root / ba.LOCKFILE
        requirements.write_bytes(b"original lock")
        original = ba._identity(requirements)
        with patch.object(ba.sysconfig, "get_config_var", return_value="other-abi"):
            self.assertNotEqual(ba._identity(requirements), original)
        requirements.write_bytes(b"changed lock")
        self.assertNotEqual(ba._identity(requirements), original)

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
            deadline = monotonic() + 10
            while not (self.root / "first").exists() and monotonic() < deadline:
                sleep(0.05)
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

    def test_tool_timeout_keeps_the_baseline_and_other_engine_results(self):
        environment, _, ready = self.fake_ready()
        payload = b"fixed model bytes"
        (self.job / "model.json").write_bytes(payload)
        model_sha = hashlib.sha256(payload).hexdigest()
        document_sha = "a" * 64
        def run(_bounded, _python, args, **_kwargs):
            if "--core" not in args:
                return {"status": "complete", "model_sha256": model_sha, "document_sha256": document_sha}
            if args[1] == "z3":
                raise subprocess.TimeoutExpired("z3", 30)
            if args[1] == "crosshair":
                progress = args[args.index("--progress") + 1]
                progress.write_text(json.dumps({"status": "partial", "model_sha256": model_sha,
                    "targets": 1, "results": [{"symbolic_cases": 2}]}), encoding="utf-8")
                raise subprocess.TimeoutExpired("crosshair", 30)
            return {"status": "searched", "model_sha256": model_sha, "targets": 1}

        with patch.object(ba, "_identity", return_value=self.key), patch.object(ba, "_run_json", side_effect=run):
            result = ba._verify(self.root, self.runtime, self.job, None, lambda: False, self.authorization,
                                ready, environment.name, document_sha)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["baseline"]["status"], "complete")
        self.assertEqual(result["engines"]["z3"]["status"], "unverified")
        self.assertEqual(result["engines"]["hypothesis"]["status"], "searched")
        self.assertEqual(result["engines"]["crosshair"]["status"], "partial")
        self.assertEqual(result["engines"]["crosshair"]["results"][0]["symbolic_cases"], 2)

    def test_saved_report_reuses_notes_and_rejects_stale_or_cancelled_updates(self):
        version = (KIT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        with zipfile.ZipFile(KIT_ROOT / "dist" / f"gitlab-workspace-kit-{version}.zip") as archive:
            scripts = self.root / ba.WIKI / "scripts"
            scripts.mkdir(parents=True)
            for name in ("frontmatter", "wiki_transaction", "check-stale", "offline_git", "bounded_process",
                         "validate-frontmatter", "rebuild-index"):
                relative = f"{ba.WIKI}/scripts/{name}.py"
                (scripts / f"{name}.py").write_bytes(archive.read(f"workflow-kit/payload/{relative}"))
        source = self.root / "service"
        source.mkdir()
        document = source / "ba.md"
        document.write_bytes(b"# User BA")
        code = source / "service.py"
        code.write_bytes(b"CAPACITY = 1\n")
        source_name = "service/service.py"
        document_sha = ba._digest(document.read_bytes())
        report_name = "wiki/synthesis/ba-verification-0123456789abcdef.md"
        report_path = self.root / report_name
        report_path.parent.mkdir(parents=True)
        model = self.job / "model.json"
        model.write_bytes(b"model receipt fixture")
        binding = {"document_sha256": document_sha, "model_sha256": ba._digest(model.read_bytes())}
        (self.job / "verified.json").write_text(json.dumps(binding), encoding="utf-8")
        note = "Reference confirmed by the analyst."
        report = f"""---
title: BA validation
type: synthesis
summary: BA validation output
sources: ["{source_name}"]
last_updated: 2026-11-30
tags: [ba]
status: active
---
# Report

<!-- codebase-wiki:user-notes:start -->
{note}
<!-- codebase-wiki:user-notes:end -->
"""
        request = self.job / "save.json"
        draft = {**binding, "sources": {source_name: ba._digest(code.read_bytes())}, "report": report}
        request.write_text(json.dumps(draft), encoding="utf-8")
        with patch.object(sys, "path", [str(scripts), *sys.path]), patch.dict(sys.modules):
            from wiki_transaction import snapshot
            save = runpy.run_path(str(HELPER.with_name("ba_verification_save.py")))["save_report"]
            snapshot_file = self.job / "wiki-snapshot.json"

            def capture():
                snapshot_file.write_text(json.dumps(snapshot(self.root)), encoding="utf-8")

            def apply(cancelled=False):
                return save(self.root, self.job, document, document_sha, source, report_name, lambda: cancelled,
                            scripts=scripts)

            capture()
            self.assertEqual(apply()["status"], "saved")
            capture()
            before = snapshot(self.root)
            self.assertIn(note, report_path.read_text(encoding="utf-8"))
            self.assertEqual((self.root / "wiki/log.md").read_text(encoding="utf-8").count("] synthesis |"), 1)
            self.assertIn("[[ba-verification-0123456789abcdef]]", (self.root / "wiki/index.md").read_text(encoding="utf-8"))

            request.write_text(json.dumps({**draft, "report": report.replace(note, "")}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "existing user notes"):
                apply()
            request.write_text(json.dumps(draft), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cancelled"):
                apply(cancelled=True)
            code.write_bytes(b"CAPACITY = 2\n")
            with self.assertRaisesRegex(ValueError, "evidence changed"):
                apply()
            self.assertEqual(snapshot(self.root), before)
            code.write_bytes(b"CAPACITY = 1\n")
            overview = self.root / "wiki/overview.md"
            overview.write_bytes(b"# New human content")
            after_edit = snapshot(self.root)
            with self.assertRaisesRegex(ValueError, "Wiki changed"):
                apply()
            self.assertEqual(snapshot(self.root), after_edit)

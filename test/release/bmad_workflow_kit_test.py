"""Bundled and external BMAD ownership across install, update, and rollback."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile

import workflow_kit_installer_test as harness
from predecessors import fixtures

ROOT = harness.ROOT
spec = importlib.util.spec_from_file_location("bmad_workflow_installer", harness.INSTALLER)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
EXTERNAL_SKILLS = tuple(name for name in harness.SKILLS if not installer.bmad_skill_name(name))


def bmad_bytes(root):
    result = {}
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root).as_posix()
        if installer.external_bmad_path(relative) or relative == "_bmad-output" or relative.startswith("_bmad-output/"):
            result[relative] = path.read_bytes()
    return result


class BmadWorkflowKitTests(unittest.TestCase):
    execute = harness.WorkflowKitInstallerTests.execute
    snapshot = harness.WorkflowKitInstallerTests.snapshot

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="bmad workflow kit ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()

    def target(self, name, *, repository=False):
        root = self.base / name
        root.mkdir(parents=True)
        if repository:
            subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True, capture_output=True)
        return root

    def apply(self, root, profile, env=None):
        return self.execute(
            "install", harness.ARCHIVE, root, harness.VERSION, "bundled",
            "--format", "tar.xz", "--entry-root", "workflow-kit",
            "--archive-sha256", installer.digest(harness.ARCHIVE.read_bytes()),
            "--profile", profile, env=env,
        )

    def rollback(self, root, transaction):
        return self.execute("rollback", root, transaction)

    def write_external(self, root, suffix=""):
        files = {
            "_bmad/config.toml": '[core]\nproject_name = "External"\n',
            "_bmad/scripts/resolve_config.py": "# user runtime\n",
            "_bmad/custom/config.toml": "# team config\n",
            "_bmad/config.user.toml": "# personal config\n",
            "_bmad/render/run/workflow.md": "# render snapshot\n",
            "_bmad/memory/project-context.md": "# user memory\n",
            "_bmad-output/specs/spec-demo/SPEC.md": "# user output\n",
            ".agents/skills/bmad-build/SKILL.md": "# external Codex skill\n",
            ".agents/skills/bmad-build/user-note.md": "# user content\n",
            ".agents/skills/bmad/SKILL.md": "# external v7 router\n",
            ".agents/skills/bmod-method/bmod.toml": "# external v7 module\n",
            ".claude/skills/bmad-help/SKILL.md": "# external Claude skill\n",
        }
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text + suffix, encoding="utf-8")

    def assert_external_mode(self, root, transaction=None):
        marker = json.loads((root / harness.MARKER).read_text(encoding="utf-8"))
        self.assertEqual("external", marker["bmadMode"])
        self.assertEqual(list(EXTERNAL_SKILLS), marker["skills"])
        self.assertNotIn("model-routing", marker["skills"])
        self.assertNotIn("model-routing", marker["capabilities"])
        self.assertNotIn("bmad-method", marker["upstream"])
        self.assertNotIn("bmad-workflow", marker["capabilities"])
        self.assertFalse(any(installer.external_bmad_path(name) for name in marker["files"]))
        if transaction:
            journal = json.loads((root / transaction).read_text(encoding="utf-8"))
            self.assertFalse(any(installer.external_bmad_path(operation["path"])
                                 for operation in journal["operations"]))
            self.assertFalse(any(operation["path"] == "_bmad-output" or operation["path"].startswith("_bmad-output/")
                                 for operation in journal["operations"]))
        ignored = (root / ".gitignore").read_text(encoding="utf-8")
        self.assertNotIn("/_bmad/", ignored)
        self.assertNotIn("/.agents/skills/bmad-", ignored)

    def test_source_is_fixed_and_payload_has_both_native_modules_and_offline_wheels(self):
        metadata = json.loads((ROOT / "resources/bmad/source.json").read_text(encoding="utf-8"))
        self.assertEqual("7.2.0", metadata["version"])
        self.assertEqual("c978bf8542c3f13f734dc70356266d40514c3a94", metadata["commit"])
        self.assertEqual(["core-tools", "method"], metadata["modules"])
        self.assertEqual(26, metadata["skillCount"])
        with zipfile.ZipFile(harness.RELEASE_ZIP) as archive:
            self.assertIn("workflow-kit/sources/bmad-method-7.2.0-codex.zip", archive.namelist())
            manifest = json.loads(archive.read("workflow-kit/manifest.json"))
            wheels = metadata["dependencyWheels"]
            self.assertEqual({"jinja2-3.1.6-py3-none-any.whl", "markupsafe-3.0.3-py3-none-any.whl",
                              "pyyaml-6.0.4-py3-none-any.whl"}, set(wheels))
            for name, wheel in wheels.items():
                path = f"_bmad/_workflowkit_wheels/{name}"
                self.assertEqual(wheel["wheelSha256"], installer.digest(archive.read(f"workflow-kit/payload/{path}")))
                self.assertEqual(wheel["wheelSha256"], installer.digest(archive.read(f"workflow-kit/repository-payload/{path}")))
            routing = tomllib.loads(archive.read("workflow-kit/payload/.agents/skills/bmod-method/help/routing.toml").decode())
            self.assertIn("{project-root}/.agents/gitlab-workspace-kit/run.py", routing["module"]["status_script"])
        self.assertEqual("7.2.0", manifest["upstream"]["bmad-method"]["version"])
        for profile in ("group", "repository"):
            skills = {name for name in manifest["profiles"][profile]["skills"] if installer.bmad_skill_name(name)}
            self.assertEqual(26, len(skills))
            self.assertTrue({"bmad", "bmod-core-tools", "bmod-method", "bmad-agent-po"}.issubset(skills))
            external = manifest["profiles"][profile]["variants"]["external"]
            self.assertNotIn("bmad-workflow", external["capabilities"])
            self.assertFalse(any(installer.external_bmad_path(name) for name in external["files"]))

    def test_external_v7_skills_are_detected_before_runtime_setup(self):
        for name in ("bmad", "bmod-method"):
            with self.subTest(skill=name):
                root = self.target(name)
                entry = root / ".agents/skills" / name / "SKILL.md"
                entry.parent.mkdir(parents=True)
                entry.write_bytes(b"# Outside WorkflowKit\n")
                result, data = self.apply(root, "group")
                self.assertEqual(0, result.returncode, result.stderr or result.stdout)
                self.assert_external_mode(root, data["transaction"])
                self.assertEqual(b"# Outside WorkflowKit\n", entry.read_bytes())
                self.assertFalse((root / "_bmad").exists())

    def test_external_install_profile_switch_repeat_and_rollback_preserve_every_byte(self):
        root = self.target("external BMAD", repository=True)
        self.write_external(root)
        before = bmad_bytes(root)
        first, first_data = self.apply(root, "group")
        self.assertEqual(0, first.returncode, first.stderr or first.stdout)
        self.assertEqual("installed", first_data["status"])
        self.assert_external_mode(root, first_data["transaction"])
        self.assertEqual(before, bmad_bytes(root))
        self.assertEqual("external", harness.WorkflowKitInstallerTests.status(self, root)["bmadMode"])

        repeated, repeated_data = self.apply(root, "group")
        self.assertEqual(0, repeated.returncode, repeated.stderr or repeated.stdout)
        self.assertEqual("unchanged", repeated_data["status"])
        self.assertEqual("external", repeated_data["bmadMode"])

        converted, converted_data = self.apply(root, "repository")
        self.assertEqual(0, converted.returncode, converted.stderr or converted.stdout)
        self.assert_external_mode(root, converted_data["transaction"])
        self.assertEqual(before, bmad_bytes(root))
        result, data = self.rollback(root, converted_data["transaction"])
        self.assertEqual(0, result.returncode, data)
        self.assertEqual(before, bmad_bytes(root))
        result, data = self.rollback(root, first_data["transaction"])
        self.assertEqual(0, result.returncode, data)
        self.assertEqual(before, bmad_bytes(root))

    def test_bmad_output_alone_does_not_suppress_the_bundled_component(self):
        root = self.target("output only")
        output = root / "_bmad-output/planning-artifacts/notes.md"
        output.parent.mkdir(parents=True)
        output.write_text("keep this existing output\n", encoding="utf-8")
        before = output.read_bytes()
        blocked_path = self.base / "no-tools"
        blocked_path.mkdir()
        environment = dict(os.environ)
        environment["PATH"] = str(blocked_path)

        result, data = self.apply(root, "group", environment)
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        self.assertEqual("bundled", data["bmadMode"])
        self.assertEqual(len(harness.SKILLS), data["skills"])
        self.assertIn("bmad-workflow", data["capabilities"])
        self.assertTrue(any("uv" in warning for warning in data["warnings"]))
        self.assertEqual(before, output.read_bytes())
        self.assertTrue((root / "_bmad/config.toml").is_file())
        self.assertEqual("installed", harness.WorkflowKitInstallerTests.status(self, root)["status"])
        repeated, unchanged = self.apply(root, "group")
        self.assertEqual(0, repeated.returncode, unchanged)
        self.assertEqual("unchanged", unchanged["status"])

    def test_bundle_defaults_config_render_and_user_state_survive_upgrade_and_rollback(self):
        for profile in ("group", "repository"):
            with self.subTest(profile=profile):
                root = self.target("服務 A Project " + profile, repository=profile == "repository")
                result, data = self.apply(root, profile)
                self.assertEqual(0, result.returncode, result.stderr or result.stdout)
                self.assertEqual("bundled", data["bmadMode"])
                self.assertEqual(len(harness.SKILLS), data["skills"])
                self.assertIn("bmad-method", data["upstreamVersions"])
                self.assertIn("bmad-workflow", data["capabilities"])

                config_path = root / "_bmad/config.toml"
                config = tomllib.loads(config_path.read_text(encoding="utf-8"))
                self.assertEqual(root.name, config["core"]["project_name"])
                self.assertEqual("{project-root}/_bmad-output", config["core"]["output_folder"])
                topology = "polyrepo" if profile == "group" else "monorepo"
                self.assertEqual(topology, config["modules"]["method"]["repo_topology"])
                self.assertEqual("installed", harness.WorkflowKitInstallerTests.status(self, root)["status"])

                uv = shutil.which("uv")
                self.assertIsNotNone(uv, "Release CI installs the pinned uv runtime.")
                runner = root / ".agents/gitlab-workspace-kit/run.py"
                helper_environment = {**os.environ, "UV_OFFLINE": "1"}
                resolve = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(runner), "--", uv, "run", "--no-cache",
                     str(root / "_bmad/scripts/resolve_config.py"), "--project-root", str(root),
                     "--key", "core.project_name", "--key", "modules.method.repo_topology"],
                    cwd=root, env=helper_environment,
                    capture_output=True, text=True, encoding="utf-8", check=False,
                )
                self.assertEqual(0, resolve.returncode, resolve.stderr or resolve.stdout)
                resolved = json.loads(resolve.stdout)
                self.assertEqual(root.name, resolved["core.project_name"])
                self.assertEqual(topology, resolved["modules.method.repo_topology"])

                bmad_skills = sorted(path for path in (root / ".agents/skills").iterdir()
                                     if path.is_dir() and installer.bmad_skill_name(path.name))
                self.assertEqual(26, len(bmad_skills))
                markdown = [path for skill in bmad_skills for path in skill.rglob("*.md")]
                for document in markdown:
                    with self.subTest(skill_document=document.relative_to(root)):
                        text = document.read_text(encoding="utf-8")
                        wrapper = 'python -X utf8 -B "{skill-root}/../../gitlab-workspace-kit/run.py" -- uv run'
                        self.assertNotIn("uv run", text.replace(wrapper, ""))
                entry = (root / ".agents/skills/bmad-build/SKILL.md").read_text(encoding="utf-8")
                self.assertIn("{skill-root}/../../gitlab-workspace-kit/run.py", entry)
                renderer = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(runner), "--", uv, "run", "--no-cache",
                     str(root / "_bmad/scripts/render_skill.py"), "--project-root", str(root),
                     "--skill", str(root / ".agents/skills/bmad-build"), "--require-version", "2"],
                    cwd=root, env=helper_environment,
                    capture_output=True, text=True, encoding="utf-8", check=False,
                )
                self.assertEqual(0, renderer.returncode, renderer.stdout or renderer.stderr)
                self.assertTrue((root / "_bmad/render/bmad-build").is_dir())
                self.assertTrue((root / ".gitlab-workspace/runtime/tmp").is_dir())
                self.assertTrue((root / ".gitlab-workspace/runtime/uv-cache").is_dir())

                preserved = {
                    "_bmad/custom/config.user.toml": b'[core]\nactive_initiative = "example"\n',
                    "_bmad/custom/team.toml": b"# team customization\n",
                    "_bmad/memory/project-context.md": b"# User memory\n",
                    "_bmad/render/personal/snapshot.md": b"# Personal render\n",
                    "_bmad-output/planning-artifacts/brief.md": b"# Work output\n",
                }
                for relative, content in preserved.items():
                    path = root / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)

                repeat, unchanged = self.apply(root, profile)
                self.assertEqual(0, repeat.returncode, unchanged)
                self.assertEqual("unchanged", unchanged["status"])
                for relative, content in preserved.items():
                    self.assertEqual(content, (root / relative).read_bytes(), relative)

                rolled, output = self.rollback(root, data["transaction"])
                self.assertEqual(0, rolled.returncode, output)
                for relative, content in preserved.items():
                    self.assertEqual(content, (root / relative).read_bytes(), relative)

    def test_managed_bmad_modification_and_unknown_skill_file_block_without_reclassification(self):
        for relative in ("_bmad/config.toml", ".agents/skills/bmad-build/user-note.md"):
            with self.subTest(relative=relative):
                root = self.target("conflict " + relative.split("/")[-1])
                result, installed = self.apply(root, "group")
                self.assertEqual(0, result.returncode, result.stderr or result.stdout)
                target = root / relative
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((target.read_bytes() if target.exists() else b"") + b"local edit\n")
                before = target.read_bytes()
                status = harness.WorkflowKitInstallerTests.status(self, root)
                self.assertEqual("error", status["status"])
                retry, output = self.apply(root, "group")
                self.assertNotEqual(0, retry.returncode)
                self.assertIn("bundled", json.loads((root / harness.MARKER).read_text(encoding="utf-8"))["bmadMode"])
                self.assertEqual(before, target.read_bytes())

    def test_external_bmad_from_1_1_baselines_remains_byte_identical_after_upgrade(self):
        runner = ROOT / "test/release/frozen_installer_runner.py"
        for version in ("1.1.0", "1.1.1"):
            with self.subTest(version=version):
                root = self.target("legacy " + version)
                self.write_external(root)
                before = bmad_bytes(root)
                old_archive = fixtures.historical(version, "workflow-kit.tar.xz")
                old_installer = fixtures.historical(version, "installer.py")
                command = [
                    sys.executable, "-X", "utf8", "-B", str(runner), str(old_installer),
                    "install", str(old_archive), str(root), version, "bundled", "--format", "tar.xz",
                    "--entry-root", "workflow-kit",
                    "--archive-sha256", installer.digest(old_archive.read_bytes()), "--profile", "group",
                ]
                legacy = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
                self.assertEqual(0, legacy.returncode, legacy.stderr or legacy.stdout)
                result, updated = self.apply(root, "group")
                self.assertEqual(0, result.returncode, result.stderr or result.stdout)
                self.assertEqual("external", updated["bmadMode"])
                self.assert_external_mode(root, updated["transaction"])
                self.assertEqual(before, bmad_bytes(root))

    def test_1_1_baseline_without_external_bmad_upgrades_to_the_bundle(self):
        version = "1.1.1"
        root = self.target("upgrade default bundle")
        old_archive = fixtures.historical(version, "workflow-kit.tar.xz")
        old_installer = fixtures.historical(version, "installer.py")
        command = [
            sys.executable, "-X", "utf8", "-B", str(ROOT / "test/release/frozen_installer_runner.py"),
            str(old_installer), "install", str(old_archive), str(root), version, "bundled", "--format", "tar.xz",
            "--entry-root", "workflow-kit", "--archive-sha256", installer.digest(old_archive.read_bytes()),
            "--profile", "group",
        ]
        legacy = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(0, legacy.returncode, legacy.stderr or legacy.stdout)
        result, updated = self.apply(root, "group")
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        self.assertEqual("bundled", updated["bmadMode"])
        self.assertTrue((root / "_bmad/config.toml").is_file())
        self.assertEqual(len(harness.SKILLS), updated["skills"])

    def test_transaction_paths_allow_only_owned_bundled_runtime_and_skills(self):
        profile = installer.PROFILE_MANIFESTS["group"]
        bundled = {
            "bmadMode": "bundled", "skills": profile["skills"],
            "files": {**profile["bmadFiles"], **profile["files"]},
        }
        allowed = installer.transaction_paths(bundled)
        self.assertIn("_bmad/config.toml", allowed)
        self.assertIn(".agents/skills/bmad-build", allowed)
        self.assertNotIn("_bmad/config.user.toml", allowed)
        self.assertNotIn("_bmad-output", allowed)

        external = {
            "bmadMode": "external", "skills": profile["variants"]["external"]["skills"],
            "files": profile["variants"]["external"]["files"],
        }
        external_allowed = installer.transaction_paths(external)
        self.assertFalse(any(installer.external_bmad_path(path) for path in external_allowed))
        with self.assertRaises(installer.KitError):
            installer.reject_bmad_operations([{"path": "_bmad/config.toml", "kind": "path"}])
        with self.assertRaises(installer.KitError):
            installer.reject_bmad_operations([{"path": "_bmad-output/data.md", "kind": "path"}])

    @unittest.skipUnless(os.name == "nt", "Windows path-length regression")
    def test_bundled_runtime_installs_from_a_long_unicode_windows_path(self):
        current = self.base
        for index in range(4):
            current = current / (f"長路徑區段 {index} " + "x" * 54)
        ordinary_root = current / ("服務 A " + "y" * 72)
        root = Path("\\\\?\\" + str(ordinary_root))
        root.mkdir(parents=True)
        self.assertGreater(len(str(root)), 260)
        self.addCleanup(shutil.rmtree, Path("\\\\?\\" + str(self.base)), ignore_errors=True)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        result, data = self.apply(root, "group")
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        self.assertEqual("bundled", data["bmadMode"])
        self.assertEqual(root.name, tomllib.loads((root / "_bmad/config.toml").read_text(encoding="utf-8"))["core"]["project_name"])
        uv = shutil.which("uv")
        self.assertIsNotNone(uv, "Release CI installs the pinned uv runtime.")
        runner = root / ".agents/gitlab-workspace-kit/run.py"
        log = self.base / "renderer.log"
        with log.open("wb") as output:
            renderer = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(runner), "--", uv, "run", "--no-cache",
                 str(root / "_bmad/scripts/render_skill.py"), "--project-root", str(root),
                 "--skill", str(root / ".agents/skills/bmad-build"), "--require-version", "2"],
                cwd=Path(sys.executable).resolve().parent, env={**os.environ, "UV_OFFLINE": "1"},
                stdout=output, stderr=subprocess.STDOUT, timeout=60, check=False,
            )
        rendered = log.read_text(encoding="utf-8", errors="replace")
        self.assertEqual(0, renderer.returncode, rendered)
        self.assertIn("FIRST STEP", rendered)
        self.assertTrue((root / "_bmad/render/bmad-build").is_dir())
        self.assertEqual("installed", harness.WorkflowKitInstallerTests.status(self, root)["status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

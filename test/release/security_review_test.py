"""Exercise the packaged security reviewer in a bound launch without the Codex plugin."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import review_launch_test as common

ROOT = Path(__file__).resolve().parents[2]


class SecurityReviewLaunch(unittest.TestCase):
    # Use the same trusted runner and marker as the other launch contract tests.
    binding = common.ReviewLaunchTests.binding
    marker = common.ReviewLaunchTests.marker
    save = common.ReviewLaunchTests.save
    invoke = common.ReviewLaunchTests.invoke
    raw = common.ReviewLaunchTests.raw

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="security-review-launch-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.install = self.base / "工作區"
        tool = "security-reviewer"
        self.project = self.install / "project"
        self.project.mkdir(parents=True)
        self.runtime = self.base / "security-runtime"
        self.runner = self.install / ".agents/gitlab-workspace-kit/run.py"
        self.skill = self.install / ".agents/skills" / tool
        self.script = self.skill / "scripts/review_session.py"
        version = (ROOT / "VERSION").read_text().strip()
        with zipfile.ZipFile(ROOT / f"dist/gitlab-workspace-kit-{version}.zip") as archive:
            prefix = "workflow-kit/payload/"
            for name in archive.namelist():
                if name.startswith((prefix + ".agents/skills/security-reviewer/", prefix + ".agents/gitlab-workspace-kit/")):
                    file = self.install / name[len(prefix):]
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_bytes(archive.read(name))
        self.marker()
        self.git("init", "-q", "-b", "main")
        (self.project / "SECURITY.md").write_text("Test policy\n")
        self.git("add", "SECURITY.md")
        self.git("commit", "-qm", "policy")
        self.request_path = self.base / "launch.json"
        binding = self.binding()
        binding.update(tool=tool, version=(self.skill / "VERSION").read_text().strip())
        binding["workflow_kit_runner"].update(security_review_launch=1, review_launch_versions=[1, 2])
        self.request = dict(schema="ReviewLaunchRequest/v2", tool=tool, request_id="a" * 32,
                            workspace=str(self.install), project=str(self.project), base="", head="",
                            runtime_root=str(self.runtime), draft_format="security-v1",
                            binding=binding, no_fetch=True, security=dict(mode="snapshot", path="SECURITY.md"))
        self.save()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.project, "-c", "user.name=Test",
             "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false", *args], text=True).strip()

    def checked(self, *args):
        result = self.invoke(*args)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_snapshot_launch_and_verified_publication(self):
        self.assertEqual(0, self.raw("capabilities", "--workspace", str(self.install)).returncode)
        self.assertTrue(self.checked("preflight")["valid"])
        self.assertFalse(self.runtime.exists())
        job = self.checked("start")
        self.assertTrue(job["no_fetch"])
        self.assertEqual(job["fixed_identity"]["head_sha"], self.git("rev-parse", "main"))
        self.assertIsNone(job["fixed_identity"]["base_sha"])
        self.assertEqual(job, self.checked("start"))
        rows = self.checked("view", "--", "--artifact", "manifest")["items"]
        self.assertEqual(len(rows), 1)
        key = rows[0]["id"]
        self.assertIn("Test policy", self.checked("view", "--", "--artifact", key)["items"][0])
        data = dict(summary="文件複核", policy="核對政策", threat_model="樣本", hardening="保存核准說明",
                    tests="未執行", next_steps="確認文件", coverage={key: dict(status="reviewed", reason="文件已讀")})
        update = self.base / "update.json"
        update.write_text(json.dumps(data))
        subprocess.run([sys.executable, "-X", "utf8", "-B", self.runner, "--", sys.executable,
                        "-X", "utf8", "-B", self.script, "step", "--runtime-root", self.runtime,
                        "--request-id", job["request_id"], "--updates-file", update], capture_output=True, check=True)
        self.assertEqual(self.checked("check")["next_action"], "finish")
        published = self.checked("finish")
        self.assertEqual(self.checked("status")["report_sha256"], published["report_sha256"])
        self.assertTrue(Path(published["report_path"]).is_file())

    def test_both_profiles_route_security_to_the_installed_skill(self):
        version = (ROOT / "VERSION").read_text().strip()
        with zipfile.ZipFile(ROOT / f"dist/gitlab-workspace-kit-{version}.zip") as archive:
            for payload in ("payload", "repository-payload"):
                root = f"workflow-kit/{payload}/.agents"
                profile = archive.read(f"{root}/gitlab-workspace-kit/profile.md").decode()
                self.assertIn("$security-reviewer", profile)
                self.assertIn("ReviewLaunchRequest/v2", profile)
                self.assertIn(b"name: security-reviewer", archive.read(f"{root}/skills/security-reviewer/SKILL.md"))

    def test_invalid_requests_do_not_start_capture(self):
        for scope in (dict(mode="diff"), dict(mode="snapshot", path="../other"), dict(mode="commit"),
                      dict(mode="snapshot", deep="no"), dict(mode="snapshot", admin=True)):
            self.request.update(security=scope)
            self.save()
            self.assertNotEqual(self.invoke("start").returncode, 0)
            self.assertFalse(self.runtime.exists())

    def test_commit_uses_real_sha_and_cancel(self):
        self.request.update(security=dict(mode="commit", commit=self.git("rev-parse", "HEAD"), deep=True))
        self.save()
        self.assertTrue(self.checked("start")["scope"]["deep"])
        self.assertEqual(self.checked("cancel")["state"], "cancelled")
        self.assertFalse((self.project / "review-reports").exists())

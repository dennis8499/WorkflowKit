"""Bound launch argv, read-only inspection and compatibility of the kit runner."""
from __future__ import annotations

from contextlib import redirect_stderr
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
COMMON = ROOT / "resources/workflow-kit/common"
spec = importlib.util.spec_from_file_location("launch_under_test", COMMON / "review_launch.py")
launch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launch)

HELPER = r'''
import json,os,sys
from pathlib import Path
args=sys.argv[1:]
action=args[0]
if action=='capabilities':
 print(json.dumps({'schema':'MergeReviewCapabilities/v1','draft_formats':['v3','compact'],
 'features':{'launch_preflight':True,'read_only_inspection':True,'operation_schema':True}}));sys.exit(0)
if '--help' in args:
 print('fixture help: '+action);sys.exit(0)
if action=='schema':
 print(json.dumps({'schema':'MergeReviewOperationSchema/v1','args':args}));sys.exit(0)
def value(key):
 return args[args.index(key)+1]
root=Path(value('--runtime-root'))
job=root/'jobs'/(value('--request-id')+'.json')
if action=='preflight':
 valid=Path(value('--workspace')).is_dir() and Path(value('--project')).is_dir()
 print(json.dumps({'schema':'MergeReviewPreflight/v1','valid':valid,'errors':[] if valid else ['missing-root']}))
 sys.exit(0 if valid else 3)
if action=='start':
 if not job.exists():
  job.parent.mkdir(parents=True,exist_ok=True);job.write_text('{}')
 print(json.dumps({'action':action,'args':args,'temp':os.environ.get('TEMP')}));sys.exit(0)
print(json.dumps({'action':action,'args':args,'temp':os.environ.get('TEMP')}))
'''


class ReviewLaunchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="review-launch-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.install = self.base / "Workspace with spaces"
        self.runner = self.install / ".agents/gitlab-workspace-kit/run.py"
        self.runner.parent.mkdir(parents=True)
        for name in ("run.py", "review_launch.py", "runner-capabilities.json"):
            shutil.copyfile(COMMON / name, self.runner.parent / name)
        self.skill = self.install / ".agents/skills/merge-reviewer"
        (self.skill / "scripts").mkdir(parents=True)
        self.script = self.skill / "scripts/review_session.py"
        self.script.write_text(HELPER, encoding="utf-8")
        (self.skill / "SKILL.md").write_text("# Fixture\n", encoding="utf-8")
        (self.skill / "VERSION").write_text("0.21.0\n", encoding="utf-8")
        self.project = self.install / "Project with spaces"
        self.project.mkdir()
        self.runtime = self.base / "native"
        self.request = {
            "schema": "ReviewLaunchRequest/v1", "tool": "merge-reviewer", "request_id": "a" * 32,
            "workspace": str(self.install), "project": str(self.project), "base": "origin/main",
            "head": "origin/feature with spaces", "runtime_root": str(self.runtime), "draft_format": "compact",
            "binding": self.binding(),
        }
        self.request_path = self.runtime.with_name("native-workflow-kit") / "launch" / ("a" * 32 + ".json")
        self.request_path.parent.mkdir(parents=True)
        self.save()
        self.marker()

    def binding(self):
        rows = launch.payload(self.skill)
        return {"schema": "InstalledReviewerBinding/v1", "tool": "merge-reviewer", "version": "0.21.0",
                "script_path": str(self.script), "script_sha256": launch.sha(self.script.read_bytes()),
                "skill_sha256": launch.sha((self.skill / "SKILL.md").read_bytes()), "payload_files": len(rows),
                "payload_sha256": launch.sha(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()),
                "workflow_kit_runner": {"script_path": str(self.runner), "script_sha256": launch.sha(self.runner.read_bytes()),
                    "review_launch_sha256": launch.sha((self.runner.parent / "review_launch.py").read_bytes()),
                    "review_launch_request": 1, "read_only_inspection": True}}

    def marker(self):
        value = {"version": "1.8.0", "files": {p.relative_to(self.install).as_posix(): launch.sha(p.read_bytes())
                 for p in self.install.rglob("*") if p.is_file()}}
        path = self.install / ".gitlab-workspace/tool-manifests/workflow-kit.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def save(self):
        raw = json.dumps(self.request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.request_path.write_bytes(raw)
        self.request_sha = launch.sha(raw)

    def invoke(self, action="status", *extra, expected=None):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(self.runner),
            "--review-request", str(self.request_path), "--expected-request-sha256", expected or self.request_sha,
            "--action", action, *extra], capture_output=True, text=True, encoding="utf-8", check=False, timeout=30)

    def raw(self, *arguments, manifest_sha=None):
        proof = ["--expected-install-manifest-sha256", manifest_sha] if manifest_sha else []
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(self.runner), "--read-only", *proof, "--",
            sys.executable, "-X", "utf8", "-B", str(self.script), *arguments], capture_output=True,
            text=True, encoding="utf-8", check=False, timeout=30)

    def files(self):
        return {str(p): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
                for p in self.base.rglob("*") if p.is_file()}

    def test_structured_start_preserves_arguments_and_prepares_separate_scratch(self):
        result = self.invoke("start")
        self.assertEqual(0, result.returncode, result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(str(self.project), value["args"][value["args"].index("--project") + 1])
        self.assertEqual("origin/feature with spaces", value["args"][value["args"].index("--head") + 1])
        self.assertEqual("compact", value["args"][value["args"].index("--draft-format") + 1])
        self.assertEqual(str(self.runtime.with_name("native-workflow-kit") / "tmp"), value["temp"])
        self.assertFalse((self.runtime / "tmp").exists())

    def use_release(self):
        original = self.skill
        self.skill = original.with_name("release-reviewer")
        shutil.copytree(original, self.skill)
        self.script = self.skill / "scripts/review_session.py"
        source = HELPER.replace("'schema':'MergeReviewCapabilities/v1'",
                                "'schema':'ReviewCapabilities/v1','tool':'release-reviewer','prepare_evidence':True")
        self.script.write_text(source.replace("MergeReviewPreflight/v1", "ReleaseReviewPreflight/v1"), encoding="utf-8")
        self.bind_release()

    def bind_release(self):
        binding = self.binding()
        binding["tool"] = "release-reviewer"
        binding["workflow_kit_runner"]["review_launch_tools"] = ["merge-reviewer", "release-reviewer"]
        self.request.update(tool="release-reviewer", draft_format="v3", binding=binding)
        self.save()
        self.marker()

    def write_release_manifest(self, **overrides):
        declaration = {"schema": "ReviewCapabilities/v1", "tool": "release-reviewer", "prepare_evidence": True,
                       "updates_schema": "ReleaseReviewUpdates/v1", "shared_cache_schema": "ReviewerSharedCache/v2",
                       "features": {"launch_preflight": True, "read_only_inspection": True}, **overrides}
        path = self.skill / "release-capabilities.json"
        path.write_text(json.dumps(declaration), encoding="utf-8")
        return path

    def test_release_launch_uses_native_arguments_and_keeps_inspection_readonly(self):
        self.use_release()
        initial = self.invoke("start")
        self.assertEqual(0, initial.returncode, initial.stderr)
        args = json.loads(initial.stdout)["args"]
        self.assertIn("--prepare-evidence", args)
        self.assertNotIn("--draft-format", args)
        before = self.files()
        status = self.invoke()
        self.assertEqual(0, status.returncode, status.stderr)
        self.assertEqual("subprocess", json.loads(status.stderr)["capabilities_source"])
        self.assertIn("--summary", json.loads(status.stdout)["args"])
        for run in (self.invoke("view", "--", "--artifact", "b" * 64),
                    self.raw("view", "--runtime-root", str(self.runtime), "--request-id",
                             self.request["request_id"], "--artifact", "b" * 64)):
            self.assertEqual(0, run.returncode, run.stderr)
            self.assertNotIn("--read-only", json.loads(run.stdout)["args"])
        self.assertEqual(before, self.files())

    def enable_v2(self, **options):
        self.request.update(schema="ReviewLaunchRequest/v2", **options)
        self.request["binding"]["workflow_kit_runner"]["review_launch_versions"] = [1, 2]
        self.save()

    def test_comparison_is_capability_gated_and_cannot_override_v1(self):
        prior = "b" * 32
        self.request["compare_with"] = prior
        self.save()
        self.assertNotEqual(0, self.invoke("start").returncode)
        self.enable_v2()
        self.assertNotEqual(0, self.invoke("start").returncode)
        self.assertFalse(self.runtime.exists())
        self.script.write_text(HELPER.replace("'operation_schema':True", "'compare_with':True"), encoding="utf-8")
        self.request["binding"] = self.binding()
        self.enable_v2()
        run = self.invoke("start")
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual(["--compare-with", prior], json.loads(run.stdout)["args"][-2:])
        self.assertNotIn("--compare-with", json.loads(self.invoke().stdout)["args"])
        self.assertNotEqual(0, self.invoke("start", "--", "--compare-with", prior).returncode)

    def test_v2_release_uses_one_literal_context_and_preserves_bound_options(self):
        self.use_release()
        self.write_release_manifest(features=dict(launch_preflight=True, read_only_inspection=True,
                                                 review_history=True, fsmonitor_control=True, rollout_review=True))
        self.bind_release()
        peer = self.install / "關聯 專案"
        peer.mkdir()
        context = {"repositories": [{"path": str(peer), "rollout": {"current": "main", "planned": "release",
                    "deploy_first": "entry", "rollback_first": "peer"}}]}
        self.enable_v2(previous_request_id="b" * 32, workspace_context=context, no_fsmonitor=True)
        before = self.files()
        self.assertEqual(0, self.invoke("preflight").returncode)
        self.assertEqual(before, self.files())
        run = self.invoke("start")
        self.assertEqual(0, run.returncode, run.stderr)
        args = json.loads(run.stdout)["args"]
        self.assertEqual(context, json.loads(args[args.index("--workspace-context-json") + 1]))
        self.assertEqual("b" * 32, args[args.index("--previous-request-id") + 1])
        self.assertIn("--no-fsmonitor", args)
        self.assertNotIn("--no-fsmonitor", json.loads(self.invoke().stdout)["args"])
        for invalid in ({"compare_with": "b" * 32}, {"previous_request_id": self.request["request_id"]},
                        {"no_fsmonitor": 1}, {"workspace_context": {"repositories": context["repositories"] * 2}},
                        {"workspace_context": {"repositories": [{"path": str(peer), "rollout": {"deploy_first": "bad"}}]}}):
            self.enable_v2(**invalid)
            self.assertNotEqual(0, self.invoke("preflight").returncode)
            for key in invalid:
                del self.request[key]

    def test_doctor_is_bound_to_installation_and_verified_siblings(self):
        self.script = self.install / ".agents/skills/codebase-wiki/scripts/doctor.py"
        self.script.parent.mkdir(parents=True)
        self.script.write_text("print('fixture doctor')", encoding="utf-8")
        self.marker()
        args = ["--root", str(self.install), "--format", "json"]
        before = self.files()
        run = self.raw(*args)
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual("fixture doctor", run.stdout.strip())
        self.assertNotEqual(0, self.raw("--root", str(self.base), "--format", "json").returncode)
        self.assertNotEqual(0, self.raw(*args, "--apply").returncode)
        self.assertEqual(before, self.files())
        self.script.with_name("other.py").write_text("changed", encoding="utf-8")
        self.assertNotEqual(0, self.raw(*args).returncode)

    def test_release_status_continuations_keep_identity_and_are_readonly(self):
        cursor = "b" * 64 + ".184"
        self.assertNotEqual(0, self.invoke("status", "--", "--outcome-cursor", cursor).returncode)
        self.use_release()
        self.write_release_manifest()
        self.bind_release()
        self.assertNotEqual(0, self.invoke("status", "--", "--outcome-cursor", cursor).returncode)
        self.write_release_manifest(features={"launch_preflight": True, "read_only_inspection": True,
                                             "published_outcome_paging": True, "published_network_log_paging": True})
        self.bind_release()
        before = self.files()
        identity = ["--request-id", self.request["request_id"], "--runtime-root", str(self.runtime)]
        for flag in ("--outcome-cursor", "--network-log-cursor"):
            for result in (self.invoke("status", "--", flag, cursor),
                           self.raw("status", "--summary", *identity, flag, cursor)):
                self.assertEqual(0, result.returncode, result.stderr)
                args = json.loads(result.stdout)["args"]
                self.assertEqual([flag, cursor], args[-2:])
                self.assertEqual(self.request["request_id"], args[args.index("--request-id") + 1])
        for extra in (["--outcome-cursor", "invalid"], ["--outcome-cursor", cursor, "--request-id", "c" * 32],
                      ["--outcome-cursor", cursor, "--network-log-cursor", cursor]):
            self.assertNotEqual(0, self.invoke("status", "--", *extra).returncode)
            self.assertNotEqual(0, self.raw("status", "--summary", *identity, *extra).returncode)
        self.assertEqual(before, self.files())

    def test_release_manifest_skips_capability_subprocess_for_bound_inspection(self):
        self.use_release()
        self.write_release_manifest()
        source = self.script.read_text(encoding="utf-8")
        self.script.write_text(source.replace("if action=='capabilities':", "if action=='capabilities':sys.exit(81)\nif False:"),
                               encoding="utf-8")
        self.bind_release()
        before = self.files()
        for action, extra in (("status", ()), ("view", ("--", "--artifact", "b" * 64))):
            with self.subTest(action=action):
                result = self.invoke(action, *extra)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(action, json.loads(result.stdout)["action"])
                self.assertEqual("verified-manifest", json.loads(result.stderr)["capabilities_source"])
        self.assertEqual(before, self.files())

    def test_release_manifest_tampering_is_rejected_before_inspection(self):
        self.use_release()
        self.write_release_manifest()
        self.bind_release()
        self.write_release_manifest(prepare_evidence=False)
        before = self.files()
        result = self.invoke("status")
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertEqual("", result.stdout)
        self.assertIn("payload changed", json.loads(result.stderr)["error"])
        self.assertEqual(before, self.files())

    def test_release_manifest_uses_the_authenticated_file_digest(self):
        self.use_release()
        path = self.write_release_manifest()
        expected = launch.sha(path.read_bytes())
        self.write_release_manifest(prepare_evidence=False)
        with self.assertRaisesRegex(ValueError, "capability manifest differs"):
            launch.installed_release_capabilities(self.script, expected)

    def test_release_manifest_invalid_or_unsupported_is_rejected_before_native_start(self):
        self.use_release()
        cases = (
            ("invalid JSON", b"{", "capability manifest is invalid"),
            ("wrong tool", {"tool": "merge-reviewer"}, "capability manifest is invalid"),
            ("dynamic field", {"runtime_root": "foreign"}, "capability manifest is invalid"),
            ("wrong updates protocol", {"updates_schema": "WrongUpdates/v1"}, "capability manifest is invalid"),
            ("wrong cache protocol", {"shared_cache_schema": "WrongCache/v1"}, "capability manifest is invalid"),
            ("nonboolean feature", {"features": {"launch_preflight": "true"}}, "capability manifest is invalid"),
            ("no prepared capture", {"prepare_evidence": False}, "lacks prepared capture support"),
            ("no read-only inspection", {"features": {"launch_preflight": True, "read_only_inspection": False}},
             "lacks the required"),
        )
        for label, data, expected in cases:
            with self.subTest(case=label):
                if isinstance(data, bytes):
                    self.write_release_manifest().write_bytes(data)
                else:
                    self.write_release_manifest(**data)
                self.bind_release()
                before = self.files()
                result = self.invoke("start")
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertEqual("", result.stdout)
                self.assertIn(expected, json.loads(result.stderr)["error"])
                self.assertEqual(before, self.files())
                self.assertFalse(self.runtime.exists())

    def test_release_runtime_write_denial_identifies_the_stage_and_directory(self):
        self.use_release()
        spec = importlib.util.spec_from_file_location("installed_runner_under_test", self.runner)
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        expected = self.runtime.with_name(self.runtime.name + "-workflow-kit") / "tmp"
        checked = runner._check_writable_directory

        cases = (("probe", str(expected / ".workflow-kit-probe-fixture"), expected),
                 ("parent", str(expected.parent), expected.parent),
                 ("no filename", None, expected))
        for label, filename, denied_path in cases:
            with self.subTest(case=label):
                def deny_temp(directory):
                    if directory == expected:
                        raise PermissionError(errno.EACCES, "access denied", filename)
                    return checked(directory)

                stderr = io.StringIO()
                before = self.files()
                with mock.patch.object(runner, "_check_writable_directory", side_effect=deny_temp), redirect_stderr(stderr):
                    code = runner.main(["--review-request", str(self.request_path), "--expected-request-sha256", self.request_sha,
                                        "--action", "start"])
                self.assertEqual(2, code)
                diagnostic, metrics = map(json.loads, stderr.getvalue().splitlines())
                self.assertEqual("ReviewLaunchError/v1", diagnostic["schema"])
                self.assertEqual("launch.runtime-not-writable", diagnostic["code"])
                self.assertEqual("retry-same-request", diagnostic["next_action"])
                self.assertTrue(diagnostic["recoverable"])
                self.assertFalse(diagnostic["terminal"] or diagnostic["child_started"] or diagnostic["existing_job"])
                self.assertEqual("prepare_runtime", diagnostic["stage"])
                self.assertEqual("start", diagnostic["action"])
                self.assertEqual(self.request["request_id"], diagnostic["request_id"])
                self.assertEqual(str(denied_path), diagnostic["path"])
                self.assertNotIn("child_seconds", metrics["timings"])
                self.assertFalse(self.runtime.exists())
                self.assertEqual(before, self.files())
        recovered = self.invoke("start")
        self.assertEqual(0, recovered.returncode, recovered.stderr)

    def test_readonly_actions_create_no_files_and_preserve_mtimes(self):
        before = self.files()
        for action, extra in (("status", ()), ("preflight", ()),
                              ("view", ("--", "--artifact", "b" * 64, "--pointer", "/lines"))):
            result = self.invoke(action, *extra)
            self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(before, self.files())
        self.assertFalse((self.runtime.with_name("native-workflow-kit") / "tmp").exists())

    def test_invalid_preflight_does_not_create_job_or_scratch(self):
        self.request["workspace"] = str(self.base / "wrong")
        self.save()
        before = self.files()
        result = self.invoke("start")
        self.assertEqual(3, result.returncode, result.stderr)
        self.assertFalse(json.loads(result.stdout)["valid"])
        self.assertFalse(self.runtime.exists())
        self.assertEqual(before, self.files())

    def test_existing_job_bypasses_live_preflight(self):
        job = self.runtime / "jobs" / ("a" * 32 + ".json")
        job.parent.mkdir(parents=True)
        job.write_text("{}")
        self.request["workspace"] = str(self.base / "no-longer-present")
        self.save()
        self.assertEqual(0, self.invoke("start").returncode)

    def test_changed_request_fails_before_child_execution(self):
        result = self.invoke(expected="0" * 64)
        self.assertEqual(2, result.returncode)
        self.assertIn("SHA-256 differs", result.stderr)
        self.assertFalse(self.runtime.exists())

    def test_changed_payload_or_launcher_is_rejected(self):
        (self.skill / "SKILL.md").write_text("changed")
        self.assertIn("payload changed", self.invoke().stderr)
        (self.skill / "SKILL.md").write_text("# Fixture\n")
        with (self.runner.parent / "review_launch.py").open("a") as stream:
            stream.write("\nraise RuntimeError('must not execute')\n")
        result = self.invoke()
        self.assertEqual(2, result.returncode)
        self.assertIn("launcher changed", result.stderr)
        self.assertNotIn("RuntimeError", result.stderr)

    def test_root_view_omits_empty_pointer_and_explains_dropped_argument(self):
        args = ["--artifact", "b" * 64]
        self.assertEqual(args, launch.view_arguments(args + ["--pointer", ""]))
        self.assertEqual(args, launch.view_arguments(args))
        self.assertEqual(args + ["--pointer", "/"], launch.view_arguments(args + ["--pointer", "/"]))
        for tail in (["--pointer"], ["--pointer", "--offset", "0"]):
            with self.assertRaisesRegex(ValueError, "omit --pointer"):
                launch.view_arguments(args + tail)
        with self.assertRaises(ValueError):
            launch.view_arguments(args + ["--pointer", "", "--pointer", "/operations"])

    def test_view_cannot_override_identity_or_mutation_mode(self):
        for flag in ("--workspace", "--request-id", "--runtime-root", "--draft-format", "--read-only"):
            result = self.invoke("view", "--", "--artifact", "b" * 64, flag, "other")
            self.assertEqual(2, result.returncode, flag)
        self.assertEqual(2, self.invoke("start", "--", "--project", str(self.project)).returncode)

    def test_bound_schema_matches_native_without_runtime_or_writes(self):
        before = self.files()
        inspected = self.invoke("schema", "--", "--operation", "read")
        native = subprocess.run([sys.executable, "-X", "utf8", "-B", str(self.script),
            "schema", "--operation", "read"], capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(0, inspected.returncode, inspected.stderr)
        self.assertEqual(native.stdout, inspected.stdout)
        self.assertEqual(["schema", "--operation", "read"], json.loads(inspected.stdout)["args"])
        self.assertFalse(self.runtime.exists())
        self.assertEqual(before, self.files())

    def test_schema_rejects_identity_override_and_missing_capability(self):
        for extra in (("--runtime-root", str(self.runtime)), ("--operation", "read", "--operation", "author"),
                      ("--operation", "read;finish"), ("--operation", "--help")):
            with self.subTest(extra=extra):
                result = self.invoke("schema", "--", *extra)
                self.assertEqual(2, result.returncode)
                self.assertFalse(self.runtime.exists())
        self.script.write_text(HELPER.replace("'operation_schema':True", "'operation_schema':False"))
        self.request["binding"] = self.binding()
        self.save()
        result = self.invoke("schema", "--", "--operation", "read")
        self.assertEqual(2, result.returncode)
        self.assertIn("lacks the required", result.stderr)

    def test_action_timings_are_structured_stderr_without_protocol_contamination(self):
        result = self.invoke("status")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("status", json.loads(result.stdout)["action"])
        metrics = json.loads(result.stderr)
        self.assertEqual("ReviewLaunchMetrics/v1", metrics["schema"])
        self.assertEqual(("status", 0), (metrics["action"], metrics["returncode"]))
        required = {"request_seconds", "binding_seconds", "capabilities_seconds", "child_seconds", "total_seconds"}
        self.assertEqual(required, set(metrics["timings"]))
        self.assertTrue(all(value >= 0 for value in metrics["timings"].values()))
        self.assertGreaterEqual(metrics["timings"]["total_seconds"], metrics["timings"]["child_seconds"])
        self.assertNotIn(str(self.install), result.stderr)

    def test_paging_file_path_is_passed_as_one_literal_argument(self):
        requests = self.base / "續讀 狀態.json"
        requests.write_text('{"schema":"MergeReviewPaging/v1","pending":[]}', encoding="utf-8")
        before = self.files()
        result = self.invoke("view", "--", "--requests-file", str(requests))
        self.assertEqual(0, result.returncode, result.stderr)
        args = json.loads(result.stdout)["args"]
        self.assertEqual(str(requests), args[args.index("--requests-file") + 1])
        self.assertEqual(1, args.count("--read-only"))
        self.assertEqual(before, self.files())

    def test_missing_native_feature_fails_without_scratch(self):
        self.script.write_text(HELPER.replace("'launch_preflight':True", "'launch_preflight':False"))
        self.request["binding"] = self.binding()
        self.save()
        result = self.invoke("start")
        self.assertEqual(2, result.returncode)
        self.assertIn("lacks the required", result.stderr)
        self.assertFalse(self.runtime.exists())

    def test_legacy_optional_binding_needs_no_retired_assets_or_request_rewrite(self):
        directory = self.runner.parent / 'scripts/syntax-context'
        self.request['binding']['workflow_kit_runner']['syntax_analysis'] = {
            'schema': 'SyntaxAnalysisBinding/v1', 'script_path': str(directory / 'cli.py'),
            'engine_sha256': 'b' * 64,
            'languages': ['csharp'], 'default_mode': 'off'}
        self.save()
        original_request = self.request_path.read_bytes()
        before = self.files()
        self.assertEqual(0, self.invoke().returncode)
        self.assertEqual(before, self.files())
        result = self.invoke('start')
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(directory.exists())
        self.assertEqual(original_request, self.request_path.read_bytes())

    def test_readonly_runner_rejects_retired_helper_before_import(self):
        script = self.runner.parent / 'scripts/syntax-context/cli.py'
        script.parent.mkdir(parents=True)
        script.write_text("raise RuntimeError('retired helper executed')\n")
        self.marker()
        before = self.files()
        result = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(self.runner), '--read-only', '--',
            sys.executable, '-X', 'utf8', '-B', str(script), 'capabilities'], capture_output=True,
            text=True, encoding='utf-8', check=False, timeout=30)
        self.assertEqual(2, result.returncode)
        self.assertNotIn('retired helper executed', result.stderr)
        self.assertEqual(before, self.files())
        self.assertFalse(self.runtime.exists())

    def test_raw_readonly_is_capability_gated_and_rejects_mutating_commands(self):
        before = self.files()
        self.assertEqual(0, self.raw("capabilities").returncode)
        self.assertEqual(0, self.raw("capabilities", "--workspace", str(self.install)).returncode)
        self.assertEqual(2, self.raw("capabilities", "--project", str(self.project)).returncode)
        inspected = self.raw("preflight", "--workspace", str(self.install), "--project", str(self.project),
                             "--base", "main", "--head", "feature", "--runtime-root", str(self.runtime), "--request-id", "a" * 32)
        self.assertEqual(0, inspected.returncode, inspected.stderr)
        result = self.raw("status", "--summary", "--runtime-root", str(self.runtime), "--request-id", "a" * 32)
        self.assertEqual(0, result.returncode, result.stderr)
        for action in ("start", "step", "finish", "cancel", "check"):
            self.assertEqual(2, self.raw(action).returncode, action)
        self.assertEqual(before, self.files())

    def test_raw_readonly_schema_and_exact_subcommand_help(self):
        before = self.files()
        schema = self.raw("schema", "--operation", "author")
        self.assertEqual(0, schema.returncode, schema.stderr)
        self.assertEqual(["schema", "--operation", "author"], json.loads(schema.stdout)["args"])
        for action in ("view", "step", "finish", "cleanup"):
            with self.subTest(action=action):
                result = self.raw(action, "--help")
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("fixture help: " + action, result.stdout.strip())
                self.assertEqual(2, self.raw(action, "--help", "--request-id", "a" * 32).returncode)
        self.assertEqual(2, self.raw("schema", "--operation", "author", "--runtime-root", str(self.runtime)).returncode)
        self.assertEqual(before, self.files())

    def test_raw_readonly_rejects_unmanaged_imports_and_legacy_capabilities(self):
        (self.skill / "scripts/extra.py").write_text("raise RuntimeError()")
        self.assertEqual(2, self.raw("capabilities").returncode)
        (self.skill / "scripts/extra.py").unlink()
        self.script.write_text(HELPER.replace("'read_only_inspection':True", "'read_only_inspection':False"))
        self.marker()
        self.assertEqual(2, self.raw("capabilities").returncode)

    def test_attested_readonly_probe_rejects_replaced_marker_before_import(self):
        marker = self.install / ".gitlab-workspace/tool-manifests/workflow-kit.json"
        proof = launch.sha(marker.read_bytes())
        authentic = self.raw("capabilities", manifest_sha=proof)
        self.assertEqual(0, authentic.returncode, authentic.stderr)
        self.assertEqual("MergeReviewCapabilities/v1", json.loads(authentic.stdout)["schema"])

        launcher = self.runner.parent / "review_launch.py"
        launcher.write_text("raise RuntimeError('replacement launcher imported')\n", encoding="utf-8")
        self.marker()
        replaced = self.raw("capabilities", manifest_sha=proof)
        self.assertEqual(2, replaced.returncode, replaced.stderr)
        self.assertEqual("launch.invalid-request", json.loads(replaced.stderr)["code"])
        self.assertIn("differs from the verified status", replaced.stderr)
        self.assertNotIn("replacement launcher imported", replaced.stderr)
        self.assertEqual("", replaced.stdout)

    def test_readonly_launcher_uses_the_single_authenticated_marker_snapshot(self):
        marker = self.install / ".gitlab-workspace/tool-manifests/workflow-kit.json"
        launcher = self.runner.parent / "review_launch.py"
        with launcher.open("a", encoding="utf-8") as content:
            content.write(f"\nPath({str(marker)!r}).write_text('{{}}', encoding='utf-8')\n")
        self.marker()
        proof = launch.sha(marker.read_bytes())
        result = self.raw("capabilities", manifest_sha=proof)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("MergeReviewCapabilities/v1", json.loads(result.stdout)["schema"])
        self.assertEqual("{}", marker.read_text(encoding="utf-8"))

    def test_unrecognized_request_fields_and_nonboolean_flags_are_rejected(self):
        for key, value in (("model", "other"), ("no_fetch", "false"), ("refresh", 1)):
            self.request[key] = value
            self.save()
            self.assertEqual(2, self.invoke().returncode, key)
            del self.request[key]

    def test_malformed_input_types_are_structured_errors_without_side_effects(self):
        original = json.loads(json.dumps(self.request))
        for key, value in (("request_id", 7), ("workspace", []), ("workspace_file", 7),
                           ("binding", None), ("project", True), ("base", {})):
            self.request = {**original, key: value}
            self.save()
            before = self.files()
            result = self.invoke("start")
            self.assertEqual(2, result.returncode, key)
            self.assertEqual("ReviewLaunchError/v1", json.loads(result.stderr)["schema"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(before, self.files())
        self.request = original
        self.request["binding"]["script_path"] = 17
        self.save()
        result = self.invoke("start")
        self.assertEqual(2, result.returncode)
        self.assertNotIn("Traceback", result.stderr)

    def test_legacy_runner_still_runs_general_commands(self):
        result = subprocess.run([sys.executable, "-B", str(self.runner), "--", sys.executable, "-c",
                                 "raise SystemExit(37)", "--review-request", "child-owned-argument"],
                                capture_output=True, timeout=30)
        self.assertEqual(37, result.returncode)

    def install_capability_manifest(self, **features):
        value = {"schema": "MergeReviewCapabilities/v1", "protocol_version": 1,
                 "draft_formats": ["v3", "compact"], "features": {"capability_manifest": True,
                    "launch_preflight": True, "read_only_inspection": True, "operation_schema": True, **features}}
        (self.skill / "capabilities.json").write_text(json.dumps(value), encoding="utf-8")
        self.request["binding"] = self.binding()
        self.save()
        self.marker()
        return value

    def test_verified_manifest_avoids_capability_subprocess_and_pins_python_and_payload(self):
        declared = self.install_capability_manifest()
        with mock.patch.object(launch.subprocess, "run", side_effect=AssertionError("extra capability process")):
            caps = launch.installed_capabilities(self.script)
        self.assertEqual(declared["features"], caps["features"])
        self.assertEqual(sys.version.split()[0], caps["python_version"])
        self.assertEqual(str(Path(sys.executable).resolve()), caps["python_executable"])
        self.assertEqual("0.21.0", caps["skill_version"])
        self.assertEqual(launch.sha((self.skill / "capabilities.json").read_bytes()), caps["capabilities_sha256"])
        before = self.files()
        result = self.invoke("status")
        self.assertEqual(0, result.returncode, result.stderr)
        metric = next(json.loads(line) for line in result.stderr.splitlines() if 'ReviewLaunchMetrics/v1' in line)
        self.assertEqual("verified-manifest", metric["capabilities_source"])
        self.assertEqual(before, self.files())

    def test_manifest_changes_are_rejected_by_original_binding_and_new_unsupported_features_still_fail(self):
        self.install_capability_manifest()
        path = self.skill / "capabilities.json"
        value = json.loads(path.read_text())
        value["features"]["read_only_inspection"] = False
        path.write_text(json.dumps(value))
        denied = self.invoke("status")
        self.assertEqual(2, denied.returncode)
        self.assertIn("payload changed", denied.stderr)
        self.request["binding"] = self.binding()
        self.save()
        self.marker()
        before = self.files()
        denied = self.invoke("status")
        self.assertEqual(2, denied.returncode)
        self.assertIn("lacks the required", denied.stderr)
        self.assertEqual(before, self.files())

    def test_malformed_manifest_cannot_supply_runtime_identity_or_trigger_writes(self):
        self.install_capability_manifest()
        path = self.skill / "capabilities.json"
        value = json.loads(path.read_text())
        value["helper_sha256"] = "0" * 64
        path.write_text(json.dumps(value))
        self.request["binding"] = self.binding()
        self.save()
        before = self.files()
        denied = self.invoke("start")
        self.assertEqual(2, denied.returncode)
        self.assertIn("capability manifest is invalid", denied.stderr)
        self.assertEqual(before, self.files())


if __name__ == "__main__":
    unittest.main()

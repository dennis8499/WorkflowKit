"""Bind two local candidate skills to the current runner without changing pinned releases."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import review_launch_test as harness


def smoke(skill):
    tool = skill.name
    merge = tool == "merge-reviewer"
    case = harness.ReviewLaunchTests()
    case.setUp()
    try:
        case.skill = case.skill.with_name(tool)
        shutil.copytree(skill, case.skill, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        case.script = case.skill / "scripts/review_session.py"
        binding = case.binding()
        binding.update(tool=tool, version=(case.skill / "VERSION").read_text(encoding="utf-8").strip())
        binding["workflow_kit_runner"]["review_launch_tools"] = [tool]
        case.request.update(tool=tool, draft_format="compact" if merge else "v3",
                            base="main", head="feature", binding=binding)
        case.save()
        case.marker()
        env = {**os.environ, "PYTHONPATH": "", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
               "GITLAB_WORKSPACE_RUNTIME_DIR": str(case.runtime.with_name("native-workflow-kit"))}
        def run(command, codes=(0,)):
            response = subprocess.run(command, cwd=case.project, env=env, capture_output=True,
                                      encoding="utf-8", timeout=120)
            if response.returncode not in codes:
                raise AssertionError((response.returncode, response.stderr[-1200:], response.stdout[-400:]))
            return response

        def action(name, *extra, codes=(0,)):
            return run([sys.executable, "-X", "utf8", "-B", str(case.runner),
                        "--review-request", str(case.request_path), "--expected-request-sha256", case.request_sha,
                        "--action", name, *extra], codes)

        def git(*args):
            run(["git", *args])
        git("init", "-b", "main")
        git("config", "user.name", "Reviewer fixture")
        git("config", "user.email", "fixture@example.invalid")
        for version in (1, 2):
            if version == 2:
                git("switch", "-c", "feature")
            (case.project / "app.py").write_text(f"value = {version}\n" + "row = 42\n" * 1900, encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "fixed")
        start = json.loads(action("start").stdout)
        case.assertEqual("ready", start["state"])
        identifier = case.request["request_id"]
        case.assertEqual(identifier, json.loads(action("status").stdout)["request_id"])
        if merge:
            artifact = start["review_policy"]["artifact"]
            root = action("view", "--", "--artifact", artifact)
            case.assertEqual(artifact, json.loads(root.stdout)["artifact"])
            missing = action("view", "--", "--artifact", artifact, "--pointer", "/absent", codes=(2,))
            diagnostic = json.loads(missing.stderr.splitlines()[0])
            case.assertFalse(diagnostic["terminal"])
            case.assertTrue(diagnostic["session_unchanged"])
        else:
            case.assertEqual("received-pages/v1", start["evidence_policy"])
            ctx = Path(start["context_dir"])
            step = [sys.executable, "-X", "utf8", "-B", str(case.script), "step",
                    "--runtime-root", str(case.runtime), "--request-id", identifier, "--response-format", "auto"]
            first = json.loads(run([*step, "--worklist", str(ctx / "review-worklist.json"),
                                    "--worklist-limit", "2"]).stdout)
            queue = first["paging"]["paging_requests_file"]
            case.assertEqual(0, first["worklist_progress"]["offset"])
            case.assertEqual("continue-reading", json.loads(action("check", codes=(0, 3)).stdout)["next_action"])
            batch = json.loads(action("view", "--", "--requests-file", queue).stdout)
            case.assertTrue(batch["results"])
            update = ctx / "received.json"
            update.write_text(json.dumps({"schema": "ReleaseReviewUpdates/v1", "request_id": identifier,
                "expected_revision": 0, "update_id": "first", "paging_receipts": [batch["paging_receipt"]]}),
                encoding="utf-8")
            accepted = json.loads(run([*step, "--updates-file", str(update)]).stdout)
            case.assertEqual(1, accepted["draft_update"]["revision"])
        case.assertEqual(identifier, json.loads(action("status").stdout)["request_id"])
        action("cancel")
        print(f"{tool} bound launch and evidence navigation passed", flush=True)
    finally:
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skills", nargs="+", type=Path)
    for source in parser.parse_args().skills:
        if source.name not in ("merge-reviewer", "release-reviewer"):
            parser.error("pass a merge-reviewer or release-reviewer skill directory")
        smoke(source.resolve(strict=True))

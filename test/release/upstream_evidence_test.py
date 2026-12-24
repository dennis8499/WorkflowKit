"""Offline receipt and fallback contracts. No network or cross-checkout needed."""
import copy
import datetime as dt
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import upstream_evidence as evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.name = "WorkflowKit"
        self.repository = "dennis8499/WorkflowKit"
        self.sha = "a" * 40
        self.version = "1.2.3"
        self.files = {"release.json": "b" * 64}
        self.now = evidence.utcnow()
        self.run = {"id": 101, "run_attempt": 2, "head_repository": {"full_name": self.repository},
                    "head_sha": self.sha, "head_branch": "main", "status": "completed", "conclusion": "success",
                    "event": "push", "path": ".github/workflows/release.yml",
                    "created_at": (self.now - dt.timedelta(minutes=2)).isoformat(), "updated_at": self.now.isoformat()}
        self.proof = {
            "schema": "release-ci-proof/v1", "checks": {"kit.repeat-install/v1": "passed"},
            "identity": {"repository": self.repository, "sha": self.sha, "version": self.version,
                         "workflow": self.run["path"], "canonical": evidence.CANONICAL,
                         "matrix": {evidence.CANONICAL: ["Windows", "3.14"]}},
            "cell": evidence.CANONICAL, "environment": ["Windows", "3.14"],
            "run_id": 101, "run_attempt": 2, "event": "push", "ref": "refs/heads/main",
            "created_at": (self.now - dt.timedelta(minutes=1)).isoformat(),
            "files": {name: {"sha256": sha} for name, sha in self.files.items()}}
        runtime = patch.object(evidence, "runtime", return_value=["Windows", "3.14"])
        runtime.start()
        self.addCleanup(runtime.stop)

    def validate(self, **fields):
        return evidence.validate({**self.proof, **fields}, self.repository, self.sha, self.version, self.files, self.run)

    def test_rejects_drift_skip_missing_stale_environment_and_failed_run(self):
        self.assertEqual(101, self.validate()["run"])
        for change in [{"run_attempt": 1}, {"ref": "refs/pull/1/merge"}, {"event": "pull_request"},
                       {"created_at": (self.now - dt.timedelta(days=8)).isoformat()},
                       {"checks": {"kit.repeat-install/v1": "skipped"}}, {"checks": {}},
                       {"files": {"release.json": {"sha256": "c" * 64}}},
                       {"environment": ["Windows", "3.11"]},
                       *[{"identity": {**self.proof["identity"], key: "different"}}
                         for key in ("sha", "repository", "version", "workflow")]]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.validate(**change)
        self.run["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            self.validate()

    def test_both_reviewer_schemas_require_their_own_case_workflow_and_expiry(self):
        for name, schema, check, days in [
            ("MergeReviewer", "release-ci-proof/v1", "review.own-impact/v1", 7),
            ("ReleaseReviewer", "release-reviewer-ci-proof/v1", "review.release-inventory/v1", 14),
        ]:
            repo = "dennis8499/" + name
            workflow = ".github/workflows/ci.yml"
            run = {**self.run, "path": workflow, "head_branch": "v1.2.3", "head_repository": {"full_name": repo},
                   "created_at": (self.now - dt.timedelta(days=days + 2)).isoformat()}
            proof = {**self.proof, "schema": schema, "ref": "refs/tags/v1.2.3", "checks": {check: "passed"},
                     "identity": {**self.proof["identity"], "workflow": workflow, "repository": repo},
                     "created_at": (self.now - dt.timedelta(days=days - 1)).isoformat()}
            args = repo, self.sha, self.version, self.files, run
            with self.subTest(name=name):
                self.assertEqual(check, evidence.validate(proof, *args)["check"])
                for change in [{"schema": "review-preview/v1"}, {"checks": {"kit.repeat-install/v1": "passed"}},
                               {"created_at": (self.now - dt.timedelta(days=days + 1)).isoformat()}]:
                    with self.assertRaises(ValueError):
                        evidence.validate({**proof, **change}, *args)

    def test_reviewer_preview_expires_and_cannot_override_ci_or_changed_content(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"RELEASE_PREVIEW_DIR": root}, clear=True):
            path = Path(root) / "MergeReviewer.json"
            args = "MergeReviewer", self.version, self.files, self.sha
            preview = {"schema": "review-preview/v1", "repository": "dennis8499/MergeReviewer",
                       "version": self.version, "files": self.files, "sha": self.sha,
                       "checks": {"review.own-impact/v1": "passed"}, "environment": evidence.runtime(),
                       "created_at": self.now.isoformat()}
            path.write_text(json.dumps(preview), encoding="utf-8")
            self.assertEqual("review.own-impact/v1", evidence.lookup(*args)["check"])
            for key, value in [("CI", "true"), ("GITHUB_ACTIONS", "true"), ("RELEASE_REUSE", "0")]:
                with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                    self.assertIsNone(evidence.lookup(*args))
            for change in [{"sha": "f" * 40}, {"files": {"release.json": "f" * 64}},
                           {"created_at": (self.now - dt.timedelta(hours=25)).isoformat()},
                           {"environment": ["Windows", "3.11"]}, {"checks": {"review.own-impact/v1": "skipped"}}]:
                path.write_text(json.dumps({**preview, **change}), encoding="utf-8")
                with self.subTest(change=change):
                    self.assertIsNone(evidence.lookup(*args))

    def test_local_preview_cannot_satisfy_ci(self):
        with tempfile.TemporaryDirectory() as root, patch.object(evidence, "GitHub"), patch.dict(
                os.environ, {"RELEASE_PREVIEW_DIR": root}, clear=True):
            path = Path(root) / "WorkflowKit.json"
            args = self.name, self.version, self.files, self.sha
            self.assertIsNone(evidence.lookup(*args))
            path.write_text(json.dumps(self.proof), encoding="utf-8")
            self.assertEqual("local-preview", evidence.lookup(*args)["source"])
            os.environ["CI"] = "true"
            self.assertIsNone(evidence.lookup(*args))
            os.environ["RELEASE_EVIDENCE_TOKEN"] = "unused"
            with patch.object(evidence, "fetch", side_effect=TimeoutError):
                self.assertIsNone(evidence.lookup(*args))
            with patch.object(evidence, "fetch", side_effect=evidence.IntegrityError):
                with self.assertRaises(evidence.IntegrityError):
                    evidence.lookup(*args)
            with patch.object(evidence, "fetch") as fetch:
                os.environ["RELEASE_REUSE"] = "0"
                self.assertIsNone(evidence.lookup(*args))
                fetch.assert_not_called()

    def test_official_release_has_to_match_both_tag_and_receipt(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("release-proof.json", json.dumps(self.proof))
        body = data.getvalue()
        item = {"name": f"release-evidence-{self.sha}-2", "id": 5, "size_in_bytes": len(body),
                "expired": False, "workflow_run": {"id": 101, "head_sha": self.sha},
                "digest": "sha256:" + evidence.digest(body)}
        release = {"tag_name": "v1.2.3", "draft": False, "prerelease": False,
                   "assets": [{"name": k, "digest": "sha256:" + v} for k, v in self.files.items()]}
        responses = {"releases/tags/v1.2.3": release,
                     "git/ref/tags/v1.2.3": {"object": {"type": "commit", "sha": self.sha}},
                     f"actions/workflows/release.yml/runs?head_sha={self.sha}&event=push&status=success&per_page=10":
                         {"workflow_runs": [self.run]},
                     "actions/runs/101/artifacts": {"artifacts": [item]}, "actions/artifacts/5/zip": body}
        api = Mock(repository=self.repository)
        api.request.side_effect = lambda path, **kwargs: copy.deepcopy(responses[path])
        args = api, self.name, self.version, self.files
        self.assertEqual(101, evidence.fetch(*args)["run"])
        with self.assertRaises(evidence.IntegrityError):
            evidence.fetch(*args, sha="f" * 40)
        item["expired"] = True
        with self.assertRaises(ValueError):
            evidence.fetch(*args)
        item["expired"] = False
        item["digest"] = "sha256:" + "d" * 64
        with self.assertRaises(ValueError):
            evidence.fetch(*args)
        release["assets"][0]["digest"] = "sha256:" + "e" * 64
        with self.assertRaises(evidence.IntegrityError):
            evidence.fetch(*args)


class SelectionTests(unittest.TestCase):
    def test_only_the_allowlisted_case_is_reused(self):
        import verified_tests
        calls = []

        class Probe(unittest.TestCase):
            def test_unit(self):
                calls.append("duplicate")

            def test_integration(self):
                calls.append("required")

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Probe)
        verified_tests.apply_evidence(suite, {Probe("test_unit").id(): {"run": 101}})
        result = unittest.TestResult()
        suite.run(result)
        self.assertEqual(["required"], calls)
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(1, len(result.skipped))
        self.assertIn("101", result.skipped[0][1])

    def test_forced_rerun_bypasses_the_lookup_and_local_artifact_reads(self):
        import verified_tests
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "RELEASE_EVIDENCE_TOKEN": "unused", "RELEASE_REUSE": "0", "RELEASE_PREVIEW_DIR": tmp}):
            with patch.object(evidence, "lookup") as lookup:
                self.assertEqual({}, verified_tests.reusable_cases(Path(tmp)))
                lookup.assert_not_called()

    def test_both_profiles_must_match_the_pinned_payload(self):
        import verified_tests
        # Exercise opt-in even when the developer runs this whole suite with reuse disabled.
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "RELEASE_EVIDENCE_TOKEN": "unused", "RELEASE_REUSE": "1"}):
            root = Path(tmp)
            (root / "VERSION").write_text("1.0.0", encoding="ascii")
            (root / "resources/offline-tools").mkdir(parents=True)
            (root / "dist").mkdir()
            snapshot = {}
            for tool in verified_tests.DUPLICATES:
                snapshot[tool] = {"commit": "a" * 40, "version": "1.0.0", "filename": tool + ".zip",
                                  "archiveSha256": evidence.digest(b"source"), "sourceKind": "official-release",
                                  "dirty": False, "files": {"VERSION": evidence.digest(b"1.0.0")}}
            (root / "resources/offline-tools/source-snapshots.json").write_text(
                json.dumps({"sources": snapshot}), encoding="utf-8")
            with zipfile.ZipFile(root / "dist/gitlab-workspace-kit-1.0.0.zip", "w") as archive:
                for tool in snapshot:
                    archive.writestr(f"workflow-kit/sources/{tool}.zip", b"source")
                    for profile in ("payload", "repository-payload"):
                        changed = profile == "repository-payload" and tool == "merge-reviewer"
                        archive.writestr(f"workflow-kit/{profile}/.agents/skills/{tool}/VERSION",
                                         b"different" if changed else b"1.0.0")
            with patch.object(evidence, "lookup", return_value={"run": 1}) as lookup:
                selected = verified_tests.reusable_cases(root)
            self.assertEqual({verified_tests.DUPLICATES["release-reviewer"][1]: {"run": 1}}, selected)
            self.assertEqual(1, lookup.call_count)


if __name__ == "__main__":
    unittest.main()

"""Offline adversarial tests for release provenance and resumable publication."""
import copy
import datetime as dt
import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock
import urllib.request
import zipfile

spec = importlib.util.spec_from_file_location("release_ci", Path(__file__).with_name("release_ci.py"))
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


class ProofTests(unittest.TestCase):
    def setUp(self):
        self.now = ci.utcnow()
        self.source = {"repository": "owner/WorkflowKit", "sha": "a" * 40,
                       "workflow": ".github/workflows/ci.yml", "version": "1.2.3",
                       "matrix": {"windows-py3.14": ["Windows", "3.14"]}, "canonical": "windows-py3.14"}
        self.run = {"id": 10, "head_sha": self.source["sha"], "head_repository": {"full_name": "owner/WorkflowKit"},
                    "path": self.source["workflow"], "created_at": self.now.isoformat(), "event": "push",
                    "head_branch": "main", "status": "completed", "conclusion": "success"}
        self.job = {"name": "Validate [windows-py3.14]", "status": "completed", "conclusion": "success", "run_attempt": 1}

    def test_main_and_manual_main_are_trusted_but_pr_and_foreign_sources_are_not(self):
        for event in ("push", "workflow_dispatch"):
            ci.validate_run(dict(self.run, event=event), self.source)
        for field, value in (("event", "pull_request"), ("head_branch", "feature"), ("head_sha", "b" * 40),
                             ("status", "in_progress"), ("conclusion", "cancelled"), ("path", "other.yml"),
                             ("head_repository", {"full_name": "attacker/WorkflowKit"})):
            with self.subTest(field=field), self.assertRaises(ci.ProofError):
                ci.validate_run(dict(self.run, **{field: value}), self.source)

    def test_expired_future_and_naive_timestamps_are_rejected(self):
        for value in ((self.now - dt.timedelta(days=8)).isoformat(), (self.now + dt.timedelta(hours=1)).isoformat(), "2026-10-16T00:00:00"):
            with self.assertRaises(ci.ProofError):
                ci.validate_run(dict(self.run, created_at=value), self.source)

    def test_fallback_is_current_matching_tag_run_only(self):
        run = dict(self.run, head_branch="v1.2.3", status="in_progress", conclusion=None)
        ci.validate_run(run, self.source, fallback=True, current_run="10", tag="v1.2.3")
        for current, tag in (("11", "v1.2.3"), ("10", "v1.2.4")):
            with self.assertRaises(ci.ProofError):
                ci.validate_run(run, self.source, fallback=True, current_run=current, tag=tag)

    def test_matrix_requires_each_cell_success_latest_attempt_and_no_duplicates(self):
        self.assertEqual(set(ci.matrix_jobs([self.job], self.source["matrix"])), {"windows-py3.14"})
        for jobs in ([], [dict(self.job, conclusion="skipped")], [dict(self.job, conclusion="cancelled")],
                     [self.job, self.job], [self.job, dict(self.job, run_attempt=2, conclusion="failure")]):
            with self.assertRaises(ci.ProofError):
                ci.matrix_jobs(jobs, self.source["matrix"])
        retry = dict(self.job, run_attempt=2)
        self.assertEqual(ci.matrix_jobs([dict(self.job, conclusion="failure"), retry], self.source["matrix"])["windows-py3.14"], retry)

    def release_assets(self):
        names = ci.asset_names(self.source["repository"], self.source["version"])
        files = {name: b"exact validated release" for name in names
                 if name != "SHA256SUMS" and not name.endswith(".sha256")}
        for name in names:
            if name == "SHA256SUMS":
                files[name] = "".join(f"{ci.digest(data)}  {key}\n" for key, data in files.items()).encode()
            elif name.endswith(".sha256"):
                asset = name.removesuffix(".sha256")
                files[name] = f"{ci.digest(files[asset])}  {asset}\n".encode()
        return files

    def artifact(self, mutate=None, extra=None):
        files = self.release_assets()
        proof = {"schema": ci.SCHEMA, "identity": copy.deepcopy(self.source), "cell": "windows-py3.14",
                 "environment": ["Windows", "3.14"], "run_id": 10, "run_attempt": 1,
                 "event": "push", "ref": "refs/heads/main", "created_at": self.now.isoformat(),
                 "files": {name: {"sha256": ci.digest(data), "bytes": len(data)} for name, data in files.items()}}
        if mutate:
            mutate(proof)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as stream:
            stream.writestr("release-proof.json", json.dumps(proof))
            for name, data in files.items():
                stream.writestr(name, data)
            if extra:
                stream.writestr(extra, b"unexpected")
        raw = buffer.getvalue()
        row = {"id": 20, "name": f"release-ci-{self.source['sha']}-windows-py3.14-1", "expired": False,
               "digest": "sha256:" + ci.digest(raw), "workflow_run": {"id": 10, "head_sha": self.source["sha"]}}
        api = mock.Mock()
        api.pages.return_value = [row]
        api.request.return_value = raw
        return api, row

    def verify(self, api):
        return ci.verify_artifacts(api, self.run, self.source, {"windows-py3.14": self.job})

    def test_exact_canonical_bytes_and_complete_artifact_inventory(self):
        api, row = self.artifact()
        self.assertEqual(self.verify(api), self.release_assets())
        for field, value in (("digest", None), ("expired", True), ("workflow_run", {"id": 9, "head_sha": self.source["sha"]})):
            saved = row[field]
            row[field] = value
            with self.assertRaises(ci.ProofError):
                self.verify(api)
            row[field] = saved
        api.pages.return_value = []
        with self.assertRaises(ci.ProofError):
            self.verify(api)

    def test_proof_and_checksum_validation_reuse_asset_digests(self):
        api, _ = self.artifact()
        expected_files = self.release_assets()
        raw = api.request.return_value
        calls = []
        original_digest = ci.digest

        def tracked_digest(data):
            calls.append(data)
            return original_digest(data)

        with mock.patch.object(ci, "digest", side_effect=tracked_digest):
            self.assertEqual(self.verify(api), expected_files)
        self.assertCountEqual(calls, [raw, *expected_files.values()])

    def test_proof_tampering_wrong_dependencies_cell_and_asset_digest_are_rejected(self):
        mutations = [lambda p: p["identity"].update(version="1.2.4"), lambda p: p.update(cell="windows-py3.10"),
                     lambda p: p.update(run_attempt=2), lambda p: p.update(ref="refs/pull/1/merge"),
                     lambda p: next(iter(p["files"].values())).update(sha256="0" * 64)]
        for mutate in mutations:
            api, _ = self.artifact(mutate)
            with self.assertRaises(ci.ProofError):
                self.verify(api)
        for extra in ("unlisted.exe", "../outside", "folder/file", "C:/outside"):
            api, _ = self.artifact(extra=extra)
            with self.assertRaises(ci.ProofError):
                self.verify(api)

    def test_cross_host_redirect_strips_token(self):
        request = urllib.request.Request("https://api.github.com/example", headers={"Authorization": "Bearer secret"})
        redirected = ci.SafeRedirect().redirect_request(request, None, 302, "", {}, "https://storage.example.com/file")
        self.assertFalse(redirected.has_header("Authorization"))
        with self.assertRaises(ci.ProofError):
            ci.SafeRedirect().redirect_request(request, None, 302, "", {}, "http://storage.example.com/file")

    def test_artifact_downloads_use_json_accept_and_release_assets_use_octet_stream(self):
        api = ci.GitHub("owner/WorkflowKit", "never-sent")
        cases = [("actions/artifacts/20/zip", "application/vnd.github+json"),
                 ("releases/assets/30", "application/octet-stream"),
                 ("https://api.github.com/repos/owner/WorkflowKit/releases/assets/30", "application/octet-stream")]
        for path, accept in cases:
            with self.subTest(path=path), mock.patch.object(api.opener, "open", return_value=io.BytesIO(b"exact binary bytes")) as opened:
                self.assertEqual(api.request(path, raw=True), b"exact binary bytes")
                self.assertEqual(opened.call_args.args[0].get_header("Accept"), accept)

    def test_local_release_matrix_and_repository_identity(self):
        repository = "owner/" + ci.PRODUCT
        _, product_spec = ci.config(repository)
        self.assertEqual(set(product_spec["cells"]), {'windows-py3.14', 'windows-py3.11'})
        self.assertEqual(product_spec["canonical"], 'windows-py3.14')
        self.assertTrue(all(environment[0] == "Windows" for environment in product_spec["cells"].values()))
        with self.assertRaisesRegex(ci.ProofError, "Unsupported repository"):
            ci.config("owner/unrelated-project")

    def test_checksums_cover_exact_asset_inventory_and_bytes(self):
        data = b"archive"
        checksum = f"{ci.digest(data)}  release.zip\n".encode()
        ci.validate_checksums({"release.zip": data, "release.zip.sha256": checksum})
        ci.validate_checksums({"release.zip": data, "SHA256SUMS": checksum})
        for files in ({"release.zip": b"changed", "SHA256SUMS": checksum},
                      {"release.zip": data, "extra": b"", "SHA256SUMS": checksum},
                      {"release.zip": data, "SHA256SUMS": checksum + checksum}):
            with self.assertRaises(ci.ProofError):
                ci.validate_checksums(files)

    def test_attempt_jobs_are_loaded_from_explicit_attempt_endpoints(self):
        api = mock.Mock()
        api.request.return_value = dict(self.run, run_attempt=2)
        def pages(path, key):
            return [dict(self.job, conclusion="failure")] if "/attempts/1/" in path else [self.job]
        api.pages.side_effect = pages
        with mock.patch.object(ci, "verify_artifacts", return_value={"asset": b"bytes"}) as verify:
            ci.verified_run(api, 10, self.source)
            self.assertEqual(verify.call_args.args[3]["windows-py3.14"]["run_attempt"], 2)

    def test_github_pagination_accepts_actual_release_array_and_actions_envelope(self):
        api = ci.GitHub("owner/WorkflowKit", "never-sent")
        with mock.patch.object(api, "request", return_value=[{"name": "release.zip"}]):
            self.assertEqual(api.pages("releases/123/assets", "assets"), [{"name": "release.zip"}])
            with self.assertRaises(ci.ProofError):
                api.pages("actions/runs/10/artifacts", "artifacts")
        with mock.patch.object(api, "request", return_value={"artifacts": [{"id": 1}]}):
            self.assertEqual(api.pages("actions/runs/10/artifacts", "artifacts"), [{"id": 1}])
            with self.assertRaises(ci.ProofError):
                api.pages("releases/123/assets", "assets")

    def test_identity_hashes_committed_bytes_across_lf_and_crlf_checkouts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repository = "owner/" + ci.PRODUCT
            version = root / ci.SPECS[ci.PRODUCT]["version"]
            version.parent.mkdir(parents=True, exist_ok=True)
            version.write_bytes(b"1.2.3\r\n")
            with mock.patch.object(ci, "git", return_value="a" * 40), \
                    mock.patch.object(ci, "git_blob", return_value=b"committed LF\n"):
                windows = ci.identity(root, repository)
                version.write_bytes(b"1.2.3\n")
                linux = ci.identity(root, repository)
            self.assertEqual(windows, linux)

    def test_manual_tag_requires_matching_source_still_in_main(self):
        api = mock.Mock()
        api.request.side_effect = [{"object": {"type": "commit", "sha": self.source["sha"]}},
                                   {"merge_base_commit": {"sha": self.source["sha"]}}]
        ci.validate_tag_target(api, "v1.2.3", self.source)
        api.request.side_effect = [{"object": {"type": "commit", "sha": self.source["sha"]}},
                                   {"merge_base_commit": {"sha": "b" * 40}}]
        with self.assertRaises(ci.ProofError):
            ci.validate_tag_target(api, "v1.2.3", self.source)
        with self.assertRaises(ci.ProofError):
            ci.validate_tag_target(api, "v1.2.4", self.source)


class WorkflowKitSourceProofTests(unittest.TestCase):
    def test_formal_tag_requires_official_candidate_promotion(self):
        root = Path(__file__).resolve().parents[1]
        records, pins = {}, []
        for tool in ('codebase-wiki', 'merge-reviewer', 'release-reviewer', 'security-reviewer', 'bmad-method'):
            basename = 'codebase-llm-wiki-codex' if tool == 'codebase-wiki' else tool
            filename = f'{basename}-1.0.0.zip'
            records[tool] = dict(version='1.0.0', filename=filename, archiveSha256='a' * 64,
                                 commit='b' * 40, dirty=False, sourceKind='official-release')
            pins.append(dict(id=tool, filename=filename, version='1.0.0', sha256='a' * 64,
                             asset=f'{basename}.zip' if tool == 'codebase-wiki' else filename))
        records['bmad-method']['sourceKind'] = 'official-cli-snapshot'

        def committed(_root, path):
            return {
                'resources/offline-tools/source-snapshots.json': json.dumps({'sources': records}),
                'scripts/build-workflow-kit.py': f'PINNED_SOURCES = {pins!r}',
                'resources/bmad/source.json': json.dumps(dict(version='1.0.0', commit='b' * 40,
                    codexArchive='bmad-method-1.0.0.zip', codexArchiveSha256='a' * 64)),
            }[path].encode()

        with mock.patch.object(ci, 'git_blob', side_effect=committed):
            ci.require_formal_workflowkit_sources(root)
            for tool in ('merge-reviewer', 'release-reviewer', 'security-reviewer'):
                with self.subTest(tool=tool):
                    records[tool]['sourceKind'] = 'local-candidate'
                    with self.assertRaisesRegex(ci.ProofError, 'promote the candidate'):
                        ci.require_formal_workflowkit_sources(root)
                    records[tool]['sourceKind'] = 'official-release'
            records['commit-reviewer'] = dict(records['merge-reviewer'])
            pins.append(dict(pins[1], id='commit-reviewer'))
            with self.assertRaisesRegex(ci.ProofError, 'Incomplete formal'):
                ci.require_formal_workflowkit_sources(root)

    def test_release_proof_rejects_uncommitted_installer_bytes(self):
        with tempfile.TemporaryDirectory(prefix='wk-proof-') as temporary:
            root = Path(temporary)
            dist = root / 'dist'
            dist.mkdir()
            installer = dist / 'workflowkit-installer-1.0.0.py'
            installer.write_bytes(b'new installer')
            with mock.patch.object(ci, 'git_blob', return_value=b'committed installer'):
                with self.assertRaisesRegex(ci.ProofError, 'differs from committed'):
                    ci.require_committed_workflowkit_installer(root, '1.0.0')
                installer.write_bytes(b'committed installer')
                with zipfile.ZipFile(dist / 'gitlab-workspace-kit-1.0.0.zip', 'w') as archive:
                    archive.writestr('workflow-kit/install.py', b'committed installer')
                ci.require_committed_workflowkit_installer(root, '1.0.0')


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.source = {"repository": "owner/WorkflowKit", "sha": "a" * 40, "version": "1.2.3"}
        self.files = {"fixture.zip": b"release bytes"}
        self.release = {"id": 1, "draft": False, "prerelease": False, "html_url": "https://github.com/owner/WorkflowKit/releases/tag/v1.2.3", "upload_url": "https://uploads.github.com/repos/owner/WorkflowKit/releases/1/assets{?name}"}
        self.assets = [{"id": 2, "name": next(iter(self.files))}]
        self.api = mock.Mock()
        self.api.pages.side_effect = lambda *args: list(self.assets)
        def request(path, method="GET", data=None, **kwargs):
            if path.startswith("git/ref/"):
                return {"object": {"type": "commit", "sha": self.source["sha"]}}
            if path.startswith("releases/tags/"):
                return self.release
            if path.startswith("compare/"):
                return {"merge_base_commit": {"sha": self.source["sha"]}}
            if path == "releases/assets/2":
                return self.files[self.assets[0]["name"]]
            if method == "PATCH":
                self.release["draft"] = False
                return self.release
            raise AssertionError((path, method))
        self.api.request.side_effect = request

    def test_identical_formal_release_is_accepted_without_mutation(self):
        result = ci.publish_assets(self.api, "v1.2.3", self.source, self.files)
        self.assertEqual(result["sha"], self.source["sha"])
        self.assertTrue(all(call.args[1:2] not in [("POST",), ("PATCH",)] for call in self.api.request.call_args_list))

    def test_publish_reuses_asset_digests_for_validation_and_result(self):
        calls = []
        validated_digests = []
        original_digest = ci.digest
        original_validate = ci._validate_checksums

        def tracked_digest(data):
            calls.append(data)
            return original_digest(data)

        def capture_validation(files, digests=None):
            validated_digests.append(dict(digests or {}))
            return original_validate(files, digests)

        with mock.patch.object(ci, "digest", side_effect=tracked_digest), \
                mock.patch.object(ci, "_validate_checksums", side_effect=capture_validation):
            result = ci.publish_assets(self.api, "v1.2.3", self.source, self.files)
        result_digests = {name: asset["sha256"] for name, asset in result["assets"].items()}
        self.assertEqual(calls, list(self.files.values()))
        self.assertEqual(validated_digests, [result_digests])

    def test_conflicting_and_missing_formal_assets_are_refused(self):
        with self.assertRaises(ci.ProofError):
            ci.publish_assets(self.api, "v1.2.3", self.source, {next(iter(self.files)): b"changed"})
        self.assets.clear()
        with self.assertRaises(ci.ProofError):
            ci.publish_assets(self.api, "v1.2.3", self.source, self.files)

    def test_completed_draft_can_resume_and_finalize(self):
        self.release["draft"] = True
        ci.publish_assets(self.api, "v1.2.3", self.source, self.files)
        self.assertFalse(self.release["draft"])
        self.assertTrue(any(call.args[1:2] == ("PATCH",) for call in self.api.request.call_args_list))

    def test_partial_draft_upload_resumes_only_missing_assets(self):
        files = {"one.zip": b"one", "two.zip": b"two"}
        assets = []
        release = dict(self.release, draft=True)
        api = mock.Mock()
        api.pages.side_effect = lambda *args: list(assets)
        fail_once = [True]
        def request(path, method="GET", data=None, **kwargs):
            if path.startswith("git/ref/"):
                return {"object": {"type": "commit", "sha": self.source["sha"]}}
            if path.startswith("releases/tags/"):
                return release
            if path.startswith("compare/"):
                return {"merge_base_commit": {"sha": self.source["sha"]}}
            if path.startswith("https://uploads.github.com/"):
                name = path.split("?name=", 1)[1]
                if name == "two.zip" and fail_once[0]:
                    fail_once[0] = False
                    raise ci.ProofError("transient upload failure")
                assets.append({"id": len(assets) + 1, "name": name})
                return assets[-1]
            if path.startswith("releases/assets/"):
                return files[assets[int(path.rsplit("/", 1)[1]) - 1]["name"]]
            if method == "PATCH":
                release["draft"] = False
                return release
            raise AssertionError((path, method))
        api.request.side_effect = request
        with self.assertRaises(ci.ProofError):
            ci.publish_assets(api, "v1.2.3", self.source, files)
        self.assertTrue(release["draft"])
        self.assertEqual([a["name"] for a in assets], ["one.zip"])
        ci.publish_assets(api, "v1.2.3", self.source, files)
        self.assertFalse(release["draft"])
        self.assertEqual([a["name"] for a in assets], ["one.zip", "two.zip"])

    def test_new_release_notes_include_verified_source_ci_and_hash_inventory(self):
        request = self.api.request.side_effect
        created = []
        def create(path, method="GET", data=None, **kwargs):
            if path.startswith("releases/tags/"):
                return None
            if path == "releases/generate-notes":
                return {"body": "Generated changes"}
            if path == "releases" and method == "POST":
                created.append(data)
                return self.release
            return request(path, method, data, **kwargs)
        self.api.request.side_effect = create
        expected_digest = ci.digest(next(iter(self.files.values())))
        with mock.patch.object(ci, "digest", wraps=ci.digest) as hash_asset:
            ci.publish_assets(self.api, "v1.2.3", self.source, self.files, proof_run_id=10)
        self.assertEqual(hash_asset.call_count, len(self.files))
        self.assertTrue(created[0]["draft"])
        self.assertIn(self.source["sha"], created[0]["body"])
        self.assertIn("/actions/runs/10", created[0]["body"])
        self.assertIn(expected_digest, created[0]["body"])


class WorkflowContractTests(unittest.TestCase):
    def test_local_workflow_matches_fixed_matrix_and_guarded_promotion(self):
        root = Path(__file__).resolve().parents[1]
        spec = ci.SPECS[ci.PRODUCT]
        text = (root / ".github/workflows" / spec["workflow"]).read_text(encoding="utf-8")
        cells = re.findall(r"^\s+- cell: (\S+)$", text, flags=re.M)
        self.assertEqual(set(cells), set(spec["cells"]))
        self.assertEqual(len(cells), len(spec["cells"]))
        for token in ("workflow_dispatch:", "pull_request:", "      - main", "release_ci.py select",
                      "release_ci.py record", "release_ci.py publish", "retention-days: 14",
                      "include-hidden-files: true", "--fallback-current-run", "needs: [select, build]",
                      "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/')"):
            self.assertIn(token, text)
        before_publish, publish = text.split("\n  publish:\n", 1)
        self.assertNotIn("contents: write", before_publish)
        self.assertIn("contents: write", publish)
        self.assertNotIn("--clobber", text)
        self.assertNotIn("package_release.py", publish)
        self.assertNotIn("npm run package", publish)


if __name__ == "__main__":
    unittest.main()

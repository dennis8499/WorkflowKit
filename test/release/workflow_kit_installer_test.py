"""Release tests for the all-in-one GitLab Workspace workflow kit."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import io
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "resources/offline-tools/workflow-kit.tar.xz"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
INSTALLER = ROOT / f"dist/workflowkit-installer-{VERSION}.py"
CURRENT_SOURCES = json.loads((ROOT / 'resources/offline-tools/source-snapshots.json').read_text(encoding='utf-8'))['sources']
RELEASE_ZIP = ROOT / f"dist/gitlab-workspace-kit-{VERSION}.zip"
SKILLS = tuple(json.loads((ROOT / "resources/offline-tools/manifest.json").read_text(encoding="utf-8"))["skills"])
MARKER = ".gitlab-workspace/tool-manifests/workflow-kit.json"


def assert_retired_tools_absent(test, target, status):
    retired = {"commit-draft", "mr-precheck", "commit-identity-freshness-v2", "ba-verification",
               "business-analysis", "system-analysis", "system-design", "notebooklm-export"}
    test.assertEqual(set(), retired.intersection(status["capabilities"]))
    test.assertNotIn("commit-reviewer", status["upstreamVersions"])
    test.assertNotIn("commit-reviewer", json.loads((target / MARKER).read_bytes())["skills"])
    for path in (".agents/skills/commit-reviewer", ".agents/gitlab-workspace-kit/scripts/ba-verification.py",
                 ".agents/skills/codebase-wiki/scripts/verify-ba.py",
                 ".agents/skills/codebase-wiki/scripts/export-notebooklm.py"):
        test.assertFalse((target / path).exists(), path)


@contextmanager
def visualization_fixture(prefix: str):
    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    fixture = Path(tempfile.mkdtemp(prefix=prefix, dir=parent)).resolve(strict=True)
    try:
        yield fixture
    finally:
        if fixture.resolve(strict=True) != fixture or fixture.parent != parent:
            raise AssertionError(f"Visualization fixture changed identity: {fixture}")
        if profiles := sorted(fixture.rglob("archify-visual-check-profile-*")):
            print(f"Browser profiles retained for diagnosis: {profiles}", file=sys.stderr)
        else:
            shutil.rmtree(fixture)


def assert_visualization_receipt(test, receipts: Path, scratch: Path, scenario: str, *, verification=None):
    summary = json.loads((receipts / "diagram.finalize-summary.json").read_bytes())
    browser = json.loads((receipts / "diagram.browser-check.json").read_bytes())
    test.assertEqual(
        {"validate": "pass", "deliver": "pass", "check": "pass", "browser-check": "pass"},
        summary["gates"],
    )
    test.assertTrue(browser["ok"])
    test.assertEqual("pass", browser["status"])
    executable = Path(browser["chrome"]["executable"]).resolve(strict=True)
    if expected := os.environ.get("ARCHIFY_CHROME"):
        test.assertEqual(Path(expected).resolve(strict=True), executable)
    test.assertTrue(scratch.is_dir())
    test.assertEqual([], list(scratch.glob("archify-visual-check-profile-*")))
    if evidence := os.environ.get("WORKFLOW_KIT_TEST_VISUAL_EVIDENCE"):
        destination = Path(evidence) / (scenario + ".json")
        destination.write_text(json.dumps({
            "summary": summary, "browser_check": browser, "verification": verification,
            "profile_root": str(scratch), "profile_cleanup_verified": True,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def assert_archify_overlay(test: unittest.TestCase, target: Path, marker: dict, wiki_state: dict) -> None:
    replacements = marker["overlays"]["archify-no-hardlink"]["replaced"]
    expected_replacements = {
        f".agents/skills/codebase-wiki/{path}"
        for path in (
            "scripts/wiki-visualize.py",
            "vendor/archify-manifest.json",
            "vendor/archify/bin/archify.mjs",
            "vendor/archify/bin/finalize.mjs",
            "vendor/archify/bin/visual-check.mjs",
            "vendor/archify/renderers/shared/atomic-output.mjs",
        )
    }
    test.assertEqual(expected_replacements, set(replacements))
    for relative, record in replacements.items():
        with test.subTest(archify_overlay_path=relative):
            digest = hashlib.sha256((target / relative).read_bytes()).hexdigest()
            test.assertEqual(record["overlay_sha256"], digest)
            test.assertEqual(record["overlay_sha256"], wiki_state["files"][relative]["sha256"])


class WorkflowKitInstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not ARCHIVE.is_file() or not RELEASE_ZIP.is_file():
            raise AssertionError("Build the workflow kit before running release tests.")

    def execute(self, *args: object, env: dict[str, str] | None = None,
                legacy_installer: Path | None = None) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        command = [sys.executable, "-X", "utf8", "-B"]
        if legacy_installer is not None:
            command.extend((str(Path(__file__).with_name("frozen_installer_runner.py")), str(legacy_installer)))
        else:
            command.append(str(INSTALLER))
        command.extend(map(str, args))
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", env=env, check=False)
        output = result.stdout.strip() or result.stderr.strip()
        try:
            data = json.loads(output)
        except json.JSONDecodeError:
            data = {"raw": output}
        return result, data

    def install(self, group: Path, *, env: dict[str, str] | None = None, archive: Path = ARCHIVE,
                archive_format: str = "tar.xz", version: str = VERSION, source: str = "bundled",
                profile: str = "group", legacy_installer: Path | None = None) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        args: list[object] = ["install", archive, group, version, source, "--format", archive_format,
                              "--entry-root", "workflow-kit", "--archive-sha256", hashlib.sha256(archive.read_bytes()).hexdigest(),
                              "--profile", profile]
        return self.execute(*args, env=env, legacy_installer=legacy_installer)

    def status(self, group: Path, expected_version: str = VERSION) -> dict[str, object]:
        result, data = self.execute("status", group, "--expected-version", expected_version)
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        return data

    def create_group(self, root: Path, *, wiki: str | None = None) -> Path:
        group = root / "測試 Group 工作區"
        group.mkdir(parents=True)
        (group / ".agents/skills/personal-helper").mkdir(parents=True)
        (group / ".agents/skills/personal-helper/SKILL.md").write_text("personal skill stays\n", encoding="utf-8")
        (group / ".codex").mkdir()
        (group / ".codex/preferences.toml").write_text("theme = 'user'\n", encoding="utf-8")
        (group / "AGENTS.md").write_text("# Group instructions\nKeep this user text.\n", encoding="utf-8")
        (group / ".local-work").mkdir()
        (group / ".local-work/config.json").write_text('{"local": true}\n', encoding="utf-8")
        (group / "docs/work/previous-work").mkdir(parents=True)
        (group / "docs/work/previous-work/workflow.md").write_text("- status: complete\n", encoding="utf-8")
        (group / "review-reports/previous").mkdir(parents=True)
        (group / "review-reports/previous/report.md").write_text("old report\n", encoding="utf-8")
        if wiki is not None:
            (group / "wiki").mkdir()
            (group / "wiki/index.md").write_text(wiki, encoding="utf-8")
        return group

    def snapshot(self, group: Path) -> dict[str, bytes]:
        if os.name == "nt":
            path = str(group.absolute())
            if not path.startswith("\\\\?\\"):
                # Staged backups can exceed MAX_PATH even when installed files fit.
                group = Path("\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path)
        result: dict[str, bytes] = {}
        for path in group.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(group).as_posix()
            if relative == ".workflow-kit-install.lock":
                continue
            result[relative] = path.read_bytes()
        return result

    def assert_group_overlays(self, group: Path) -> None:
        wiki = group / ".agents/skills/codebase-wiki"
        reviewer = group / ".agents/skills/merge-reviewer"
        self.assertIn("Group", (wiki / "SKILL.md").read_text(encoding="utf-8"))
        self.assertFalse((wiki / "references/development-spec-workflow.md").exists())
        for path in (reviewer / "scripts/review_workspace.py", reviewer / "scripts/review_session.py"):
            with self.subTest(path=path):
                self.assertTrue(path.is_file())
        self.assertFalse((reviewer / 'scripts/group_review.py').exists())
        self.assertFalse((reviewer / 'scripts/legacy_receipt_runtime/verify.py').exists())
        self.assertFalse((reviewer / 'scripts/mr_contract.py').exists())

        state_path = wiki / "install-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        overlay = json.loads((group / MARKER).read_text(encoding="utf-8"))["overlays"]["codebase-wiki"]
        for relative in (*overlay["added"], *overlay["replaced"]):
            with self.subTest(wiki_overlay_path=relative):
                self.assertEqual(hashlib.sha256((group / relative).read_bytes()).hexdigest(),
                                 state["files"][relative]["sha256"])
        installed = json.loads((group / MARKER).read_text(encoding="utf-8"))
        self.assertEqual(2, installed["workspaceContract"])
        self.assertEqual(64, len(installed["payloadSha256"]))
        assert_archify_overlay(self, group, installed, state)


    def test_uninstalled_status_is_read_only_in_git_and_plain_roots(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-read-only-status-") as temporary:
            for kind in ("repository", "group"):
                with self.subTest(kind=kind):
                    root = Path(temporary) / kind
                    root.mkdir()
                    if kind == "repository":
                        subprocess.run(["git", "init", "-b", "main", str(root)], check=True,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    before = self.snapshot(root)
                    directories = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()}
                    for _ in range(3):
                        self.assertEqual("missing", self.status(root)["status"])
                    self.assertEqual(before, self.snapshot(root))
                    self.assertEqual(directories, {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_dir()})
                    self.assertFalse((root / ".workflow-kit-install.lock").exists())
                    if kind == "repository":
                        result = subprocess.run(["git", "-C", str(root), "status", "--porcelain"],
                                                check=True, capture_output=True, text=True)
                        self.assertEqual("", result.stdout)
                    legacy = root / ".agents/skills/merge-reviewer/SKILL.md"
                    legacy.parent.mkdir(parents=True)
                    legacy.write_text("legacy skill\n", encoding="utf-8")
                    before = self.snapshot(root)
                    self.assertEqual("needs-cleanup", self.status(root)["status"])
                    self.assertEqual(before, self.snapshot(root))
                    self.assertFalse((root / ".workflow-kit-install.lock").exists())

    def test_installed_wiki_transaction_preserves_page_index_log_and_stale_user_edits(self) -> None:
        with tempfile.TemporaryDirectory(prefix='kit-wiki-write-') as temporary:
            root = Path(temporary)
            for profile in ('group', 'repository'):
                with self.subTest(profile=profile):
                    target = self.create_group(root / profile, wiki='# User Wiki\n')
                    if profile == 'repository':
                        subprocess.run(['git', 'init', '--quiet', str(target)], check=True)
                    installed, receipt = self.install(target, profile=profile)
                    self.assertEqual(0, installed.returncode, receipt)
                    runner = target / '.agents/gitlab-workspace-kit/run.py'
                    writer = target / '.agents/skills/codebase-wiki/scripts/wiki-write.py'

                    def wiki(*arguments):
                        return subprocess.run([sys.executable, '-X', 'utf8', '-B', str(runner), '--',
                                               sys.executable, '-X', 'utf8', '-B', str(writer), *arguments,
                                               '--root', str(target)], cwd=target, capture_output=True, text=True,
                                              encoding='utf-8', check=False)

                    log = target / 'wiki/log.md'
                    history = b'# Wiki log\n\n## [2026-01-05] init | User history\n\n- Affected pages: [[index]]\n'
                    prior = b'---\nlast_updated: 2026-01-05\n---\n' + history
                    log.write_bytes(prior)
                    index = target / 'wiki/index.md'
                    preview = wiki('snapshot')
                    self.assertEqual(0, preview.returncode, preview.stderr)
                    snapshot = json.loads(preview.stdout)['snapshot']
                    plan_file = root / f'{profile}-plan.json'
                    page = target / 'wiki/modules/orders.md'
                    plan = {'schema': 'codebase-wiki-write/v1', 'snapshot': snapshot,
                            'writes': {'wiki/index.md': '# User Wiki\n\n- [[orders]]\n',
                                       'wiki/modules/orders.md': '# Orders request\n'}, 'deletes': [],
                            'log_append': '## [2026-12-04] ingest | Orders\n\n- Affected pages: [[orders]], [[index]]'}
                    index.write_text('# Newer user edit\n', encoding='utf-8')
                    plan_file.write_text(json.dumps(plan), encoding='utf-8')
                    refused = wiki('apply', '--plan', str(plan_file))
                    self.assertEqual(2, refused.returncode)
                    self.assertFalse(page.exists())
                    self.assertEqual('# Newer user edit\n', index.read_text(encoding='utf-8'))
                    self.assertEqual(prior, log.read_bytes())

                    preview = wiki('snapshot')
                    self.assertEqual(0, preview.returncode, preview.stderr)
                    plan['snapshot'] = json.loads(preview.stdout)['snapshot']
                    plan['writes']['wiki/index.md'] = '# Newer user edit\n\n- [[orders]]\n'
                    plan_file.write_text(json.dumps(plan), encoding='utf-8')
                    written = wiki('apply', '--plan', str(plan_file))
                    self.assertEqual(0, written.returncode, written.stderr)
                    self.assertEqual('# Orders request\n', page.read_text(encoding='utf-8'))
                    self.assertEqual(plan['writes']['wiki/index.md'], index.read_text(encoding='utf-8'))
                    expected = (b'---\nlast_updated: 2026-12-04\n---\n' + history + b'\n\n'
                                + plan['log_append'].encode('utf-8') + b'\n')
                    self.assertEqual(expected, log.read_bytes())

    def test_tar_and_zip_inspect_enforce_version_contract_hashes_and_safe_paths(self) -> None:
        for archive, archive_format in ((ARCHIVE, "tar.xz"), (RELEASE_ZIP, "zip")):
            result, data = self.execute("inspect", archive, "--format", archive_format, "--expected-version", VERSION)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            self.assertEqual(len(SKILLS), data["skills"])
            self.assertEqual(VERSION, data["version"])

        mismatch, mismatch_data = self.execute("inspect", ARCHIVE, "--format", "tar.xz", "--expected-version", "0.8.9")
        self.assertNotEqual(0, mismatch.returncode)
        self.assertIn("0.8.9", str(mismatch_data))

        with tempfile.TemporaryDirectory(prefix="kit-tamper-") as temporary:
            damaged = Path(temporary) / "damaged.zip"
            with zipfile.ZipFile(RELEASE_ZIP) as source, zipfile.ZipFile(damaged, "w", zipfile.ZIP_DEFLATED) as target:
                for item in source.infolist():
                    content = source.read(item.filename)
                    if item.filename.endswith("/.agents/gitlab-workspace-kit/profile.md"):
                        content += b"\nlocal tampering\n"
                    target.writestr(item.filename, content)
            damaged_result, _ = self.execute("inspect", damaged, "--format", "zip", "--expected-version", VERSION)
            self.assertNotEqual(0, damaged_result.returncode)

            traversal = Path(temporary) / "traversal.zip"
            with zipfile.ZipFile(traversal, "w") as archive:
                archive.writestr("workflow-kit/../escape.txt", "unsafe")
            traversal_result, _ = self.execute("inspect", traversal, "--format", "zip", "--expected-version", VERSION)
            self.assertNotEqual(0, traversal_result.returncode)

            for mutation in ("overlay-payload", "overlay-manifest", "undeclared-file", "release-payload", "release-source",
                             "kit-skill-payload", "kit-skill-extra", "kit-skill-missing"):
                with self.subTest(mutation=mutation):
                    damaged_overlay = Path(temporary) / f"{mutation}.zip"
                    with zipfile.ZipFile(RELEASE_ZIP) as source:
                        entries = {item.filename: source.read(item.filename) for item in source.infolist()}
                    manifest_path = "workflow-kit/manifest.json"
                    manifest = json.loads(entries[manifest_path].decode("utf-8"))
                    if mutation == "overlay-payload":
                        relative = next(iter(manifest["overlays"]["codebase-wiki"]["replaced"]))
                        archive_path = f"workflow-kit/payload/{relative}"
                        entries[archive_path] += b"\nchanged after overlay pinning\n"
                        manifest["files"][relative] = hashlib.sha256(entries[archive_path]).hexdigest()
                    elif mutation == "overlay-manifest":
                        manifest["overlays"]["codebase-wiki"]["added"][".agents/skills/codebase-wiki/unlisted.md"] = "0" * 64
                    elif mutation == "release-payload":
                        relative = ".agents/skills/release-reviewer/scripts/release_report.py"
                        archive_path = f"workflow-kit/payload/{relative}"
                        entries[archive_path] += b"\nchanged native release payload\n"
                        manifest["files"][relative] = hashlib.sha256(entries[archive_path]).hexdigest()
                    elif mutation == "release-source":
                        asset = manifest["upstream"]["release-reviewer"]["asset"]
                        entries[f"workflow-kit/sources/{asset}"] += b"changed source"
                    elif mutation == "kit-skill-payload":
                        relative = ".agents/skills/output-style/SKILL.md"
                        archive_path = f"workflow-kit/payload/{relative}"
                        entries[archive_path] += b"\nchanged kit-owned Skill\n"
                        manifest["files"][relative] = hashlib.sha256(entries[archive_path]).hexdigest()
                    elif mutation == "kit-skill-extra":
                        relative = ".agents/skills/output-style/unlisted.md"
                        content = b"not a pinned kit-owned resource\n"
                        entries[f"workflow-kit/payload/{relative}"] = content
                        manifest["files"][relative] = hashlib.sha256(content).hexdigest()
                    elif mutation == "kit-skill-missing":
                        relative = ".agents/skills/output-style/references/examples.md"
                        del entries[f"workflow-kit/payload/{relative}"]
                        del manifest["files"][relative]
                    else:
                        relative = ".agents/skills/merge-reviewer/unlisted.md"
                        content = b"not declared by any overlay\n"
                        entries[f"workflow-kit/payload/{relative}"] = content
                        manifest["files"][relative] = hashlib.sha256(content).hexdigest()
                    if mutation != "overlay-manifest":
                        canonical_files = json.dumps(manifest["files"], ensure_ascii=False, sort_keys=True,
                                                     separators=(",", ":")).encode("utf-8")
                        manifest["payloadSha256"] = hashlib.sha256(canonical_files).hexdigest()
                    entries[manifest_path] = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
                    with zipfile.ZipFile(damaged_overlay, "w", zipfile.ZIP_DEFLATED) as target:
                        for name, content in entries.items():
                            target.writestr(name, content)
                    rejected, _ = self.execute("inspect", damaged_overlay, "--format", "zip", "--expected-version", VERSION)
                    self.assertNotEqual(0, rejected.returncode)

    def test_manifest_pins_all_sources_and_the_workspace_profile(self) -> None:
        result, data = self.execute("inspect", ARCHIVE, "--format", "tar.xz", "--expected-version", VERSION)
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        import importlib.util
        spec = importlib.util.spec_from_file_location("workflow_kit_release_test", INSTALLER)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        manifest, _ = module.import_package(ARCHIVE, "tar.xz", VERSION)
        self.assertEqual(list(SKILLS), manifest["skills"])
        self.assertEqual({name: item['version'] for name, item in CURRENT_SOURCES.items()},
                         {name: item["version"] for name, item in manifest["upstream"].items()})
        self.assertEqual(CURRENT_SOURCES["codebase-wiki"]["version"], manifest["upstream"]["codebase-wiki"]["version"])
        self.assertEqual(2, manifest["workspaceContract"])
        self.assertEqual({"codebase-wiki", "archify-no-hardlink", "bmad-runner"}, set(manifest["overlays"]))
        self.assertTrue(all(overlay["added"] or overlay["replaced"]
                            for overlay in manifest["overlays"].values()))
        self.assertEqual(64, len(manifest["payloadSha256"]))
        self.assertEqual(64, len(manifest["customProfile"]["files"]["profile.md"]))
        for profile_name in ("group", "repository"):
            self.assertIn("visualize", manifest["profiles"][profile_name]["capabilities"])
        labels = {'codebase-wiki': 'Codebase LLM Wiki',
                  'merge-reviewer': 'MergeReviewer', 'release-reviewer': 'ReleaseReviewer',
                  'bmad-method': 'BMAD Method'}
        self.assertEqual(len(labels) + 1, len(manifest['sourceSummary']))
        compatibility = manifest["upstream"]["release-reviewer"]
        self.assertEqual(
            f"ReleaseReviewer minimum version {compatibility['minimumVersion']} with payload SHA-256 {compatibility['payloadSha256']}.",
            manifest["sourceSummary"][0],
        )
        for note, (tool, label) in zip(manifest['sourceSummary'][1:], labels.items()):
            prefix = f"Official {label}" if tool == 'bmad-method' else f"Native {label} {CURRENT_SOURCES[tool]['version']} "
            self.assertTrue(note.startswith(prefix), note)
        prefix = ".agents/skills/output-style/"
        for relative in ("SKILL.md", "agents/openai.yaml", "references/examples.md"):
            resource = prefix + relative
            expected = hashlib.sha256((ROOT / "resources/workflow-kit/skills/output-style" / relative).read_bytes()).hexdigest()
            self.assertEqual(expected, manifest["files"][resource])
            for profile in ("group", "repository"):
                self.assertIn("output-style", manifest["profiles"][profile]["skills"])
                self.assertEqual(expected, manifest["profiles"][profile]["files"][resource])
        self.assertEqual(len(SKILLS), data["skills"])

    def test_visualization_capability_is_installed_for_group_and_repository_profiles(self) -> None:
        with visualization_fixture("kit-visualization-") as base:
            targets = [(self.create_group(base, wiki="# Group Wiki\n"), "group")]
            repository_parent = base / "repository"
            repository_parent.mkdir()
            repository = self.create_group(repository_parent, wiki="# Repository Wiki\n")
            initialized = subprocess.run(["git", "init", "--quiet", "-b", "main", str(repository)],
                                         capture_output=True, text=True, encoding="utf-8", check=False)
            self.assertEqual(0, initialized.returncode, initialized.stderr)
            targets.append((repository, "repository"))

            for target, expected_profile in targets:
                with self.subTest(profile=expected_profile):
                    source = target / "src/evidence.md"
                    source.parent.mkdir(parents=True, exist_ok=True)
                    source.write_text("The root node appears in this fixture.\n", encoding="utf-8")
                    (target / "wiki/overview.md").write_text("# Evidence page\nThe root node is documented here.\n", encoding="utf-8")
                    installed, result = self.install(target, profile=expected_profile)
                    self.assertEqual(0, installed.returncode, installed.stderr or installed.stdout)
                    self.assertEqual(expected_profile, result["profile"])
                    status = self.status(target)
                    self.assertEqual(CURRENT_SOURCES["codebase-wiki"]["version"], status["upstreamVersions"]["codebase-wiki"])
                    self.assertIn("visualize", status["capabilities"])
                    wiki_capabilities = json.loads(
                        (target / ".agents/skills/codebase-wiki/capabilities.json").read_text(encoding="utf-8")
                    )
                    self.assertEqual(9, wiki_capabilities["contract_version"])
                    tgrep_manifest = json.loads(
                        (target / ".agents/skills/codebase-wiki/bin/tgrep-manifest.json").read_text(encoding="utf-8")
                    )
                    self.assertEqual("MIT", tgrep_manifest["license"])
                    license_file = target / ".agents/skills/codebase-wiki" / tgrep_manifest["license_file"]
                    self.assertEqual(tgrep_manifest["license_sha256"], hashlib.sha256(license_file.read_bytes()).hexdigest())

                    script = target / ".agents/skills/codebase-wiki/scripts/wiki-visualize.py"
                    verify = subprocess.run(
                        [sys.executable, "-X", "utf8", "-B", str(script), "verify", "--bundle", "--root", str(target), "--format", "json"],
                        cwd=target, capture_output=True, text=True, encoding="utf-8", check=False,
                    )
                    self.assertEqual(0, verify.returncode, verify.stderr or verify.stdout)
                    archify = json.loads(verify.stdout)["bundle"]
                    self.assertEqual("3.2.0", archify["version"])
                    self.assertEqual(200, archify["files"])
                    archify_manifest = json.loads(
                        (target / ".agents/skills/codebase-wiki/vendor/archify-manifest.json").read_text(encoding="utf-8")
                    )
                    self.assertEqual("MIT", archify_manifest["license"])
                    self.assertFalse((target / ".agents/skills/archify").exists())

                    def complete_candidate(plan: dict[str, object]) -> None:
                        candidate_path = Path(plan["candidate"])
                        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
                        candidate["nodes"] = [{"id": "root", "label": "Root"}]
                        candidate_path.write_text(json.dumps(candidate, ensure_ascii=False, indent=2), encoding="utf-8")
                        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
                        mapping = {
                            "schema": "codebase-wiki-visualization-evidence/v1",
                            "claims": [{"element_id": "nodes:root", "evidence": [
                                {"path": "src/evidence.md", "sha256": source_hash},
                            ]}],
                            "gaps": [],
                        }
                        Path(plan["evidence_map"]).write_text(
                            json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8"
                        )

                    def publish(plan: dict[str, object], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
                        return subprocess.run(
                            [sys.executable, "-X", "utf8", "-B", str(script), "publish", "--root", str(target),
                             "--plan", str(plan["plan"]), "--format", "json"],
                            cwd=target, capture_output=True, text=True, encoding="utf-8", env=env, check=False,
                        )

                    visual_spec = importlib.util.spec_from_file_location(
                        f"workflow_kit_visualize_{expected_profile}", script
                    )
                    self.assertIsNotNone(visual_spec)
                    visualize = importlib.util.module_from_spec(visual_spec)
                    assert visual_spec and visual_spec.loader
                    sys.path.insert(0, str(script.parent))
                    try:
                        visual_spec.loader.exec_module(visualize)
                    finally:
                        sys.path.remove(str(script.parent))

                    before = self.snapshot(target)
                    browser_temp = base / f"browser-{expected_profile}"
                    browser_temp.mkdir()
                    browser_env = {**os.environ, "TEMP": str(browser_temp), "TMP": str(browser_temp),
                                   "TMPDIR": str(browser_temp)}
                    prepared_result = subprocess.run(
                        [sys.executable, "-X", "utf8", "-B", str(script), "prepare", "--root", str(target),
                         "--type", "tree", "--slug", "kit-fixture", "--title", "Kit Fixture",
                         "--wiki-page", "wiki/overview.md", "--source", "src/evidence.md", "--format", "json"],
                        cwd=target, env=browser_env, capture_output=True, text=True, encoding="utf-8", check=False,
                    )
                    self.assertEqual(0, prepared_result.returncode, prepared_result.stderr or prepared_result.stdout)
                    prepared = json.loads(prepared_result.stdout)
                    workdir = Path(json.loads(Path(prepared["plan"]).read_text(encoding="utf-8"))["workdir"])
                    workdir.resolve().relative_to(browser_temp.resolve())
                    self.assertEqual(before, self.snapshot(target))
                    complete_candidate(prepared)

                    def wiki_snapshot() -> dict[str, bytes]:
                        wiki = target / "wiki"
                        return {path.relative_to(wiki).as_posix(): path.read_bytes()
                                for path in wiki.rglob("*") if path.is_file() and not path.is_symlink()}

                    plan_args = argparse.Namespace(root=target, plan=Path(prepared["plan"]))
                    failure_snapshot = wiki_snapshot()
                    bundle = json.loads(verify.stdout)["bundle"]
                    original_source = source.read_bytes()
                    try:
                        source.write_text("Changed after visualization preparation.\n", encoding="utf-8")
                        with mock.patch.object(visualize, "validate_bundle", return_value=bundle):
                            with self.assertRaisesRegex(visualize.VisualizeError, "evidence changed after prepare"):
                                visualize.publish(plan_args)
                        self.assertEqual(failure_snapshot, wiki_snapshot())
                    finally:
                        source.write_bytes(original_source)

                    with mock.patch.object(visualize, "validate_bundle", return_value=bundle), \
                         mock.patch.object(visualize.shutil, "which", return_value=None):
                        with self.assertRaisesRegex(visualize.VisualizeError, "Node.js is unavailable"):
                            visualize.publish(plan_args)
                    self.assertEqual(failure_snapshot, wiki_snapshot())

                    candidate_path = Path(prepared["candidate"])
                    candidate_before = candidate_path.read_bytes()
                    candidate_path.write_text("{broken", encoding="utf-8")
                    with mock.patch.object(visualize, "validate_bundle", return_value=bundle):
                        with self.assertRaisesRegex(visualize.VisualizeError, "not valid UTF-8 JSON"):
                            visualize.publish(plan_args)
                    self.assertEqual(failure_snapshot, wiki_snapshot())
                    candidate_path.write_bytes(candidate_before)

                    runtime_error = {"code": "viewer/browser-check-runtime"}
                    cleanup_error = {"code": "viewer/temp-cleanup-incomplete"}
                    binding_error = {"code": "viewer/artifact-binding"}
                    for scenario, diagnostics, expected in (
                        ("runtime", [runtime_error], 2),
                        ("cleanup", [cleanup_error], 1),
                        ("runtime-and-cleanup", [runtime_error, cleanup_error], 1),
                        ("runtime-and-binding", [runtime_error, binding_error], 1),
                    ):
                        with self.subTest(failure=scenario):
                            receipt = {"failedStage": "browser-check", "diagnostics": diagnostics}
                            with mock.patch.object(visualize, "run_bounded", side_effect=[
                                subprocess.CompletedProcess([], 0, stdout="v24.0.0\n"),
                                subprocess.CompletedProcess([], 1, stdout=json.dumps(receipt).encode("utf-8")),
                            ]):
                                with self.assertRaisesRegex(visualize.VisualizeError, "failed at browser-check") as raised:
                                    visualize.publish(plan_args)
                            self.assertEqual(expected, raised.exception.code)
                            self.assertEqual(failure_snapshot, wiki_snapshot())

                    published = publish(prepared, env=browser_env)
                    details = published.stderr or published.stdout
                    failure_receipt = workdir / "diagram.finalize-summary.json"
                    if published.returncode and failure_receipt.is_file():
                        details += "\n" + failure_receipt.read_text(encoding="utf-8")
                    self.assertEqual(0, published.returncode, details)
                    publication = json.loads(published.stdout)
                    self.assertTrue(publication["ok"])
                    self.assertEqual({"validate", "deliver", "check", "browser-check"}, set(publication["gates"]))
                    self.assertTrue((target / publication["artifact"]).is_file())
                    verify_run = subprocess.run(
                        [sys.executable, "-X", "utf8", "-B", str(script), "verify", "--root", str(target),
                         "--run", publication["artifact"].removesuffix("/diagram.html"), "--format", "json"],
                        cwd=target, capture_output=True, text=True, encoding="utf-8", check=False,
                    )
                    self.assertEqual(0, verify_run.returncode, verify_run.stderr or verify_run.stdout)
                    verification = json.loads(verify_run.stdout)
                    self.assertTrue(verification["evidence_fresh"])
                    receipts = (target / publication["artifact"]).parent / "receipts"
                    assert_visualization_receipt(self, receipts, browser_temp, f"install-{expected_profile}",
                                                 verification=verification)

    def test_both_payloads_keep_native_reviewers_without_syntax_assets(self) -> None:
        with zipfile.ZipFile(RELEASE_ZIP) as archive:
            manifest = json.loads(archive.read('workflow-kit/manifest.json'))
            self.assertNotIn('syntax-context', manifest['capabilities'])
            self.assertFalse(any('syntax-context' in name or '_workflow_kit_syntax' in name
                                 for name in archive.namelist()))
            for tool in ('merge-reviewer', 'release-reviewer'):
                asset = manifest['upstream'][tool]['asset']
                with zipfile.ZipFile(io.BytesIO(archive.read('workflow-kit/sources/' + asset))) as native:
                    original = {name.removeprefix(tool + '/'): native.read(name)
                                for name in native.namelist() if not name.endswith('/')}
                for profile in ('payload', 'repository-payload'):
                    with self.subTest(tool=tool, profile=profile):
                        prefix = 'workflow-kit/' + profile + '/.agents/skills/' + tool + '/'
                        installed = {name.removeprefix(prefix): archive.read(name)
                                     for name in archive.namelist() if name.startswith(prefix)}
                        self.assertEqual(original.keys(), installed.keys())
                        for name, content in original.items():
                            self.assertEqual(content, installed[name], name)

    def assert_installed_wiki_doctor(self, target: Path) -> None:
        before = self.snapshot(target)
        doctor = target / ".agents/skills/codebase-wiki/scripts/doctor.py"
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(doctor), "--root", str(target), "--format", "json"],
            cwd=target, capture_output=True, text=True, encoding="utf-8", timeout=90,
        )
        self.assertEqual(0, result.returncode, result.stderr or result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual("target", report["installation"])
        checks = {item["check"]: item for item in report["checks"]}
        self.assertEqual("pass", checks["installation"]["status"])
        self.assertEqual(CURRENT_SOURCES["codebase-wiki"]["version"], checks["installation"]["detail"])
        self.assertEqual("pass", checks["codex"]["status"])
        self.assertEqual(before, self.snapshot(target))

    def test_bundled_and_external_profiles_install_with_current_native_versions(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-profile-matrix-") as temporary:
            base = Path(temporary)
            for profile in ("group", "repository"):
                for bmad_mode in ("bundled", "external"):
                    with self.subTest(profile=profile, bmadMode=bmad_mode):
                        case_root = base / f"{profile}-{bmad_mode}"
                        case_root.mkdir()
                        target = self.create_group(case_root)
                        if profile == "repository":
                            initialized = subprocess.run(
                                ["git", "init", "--quiet", "-b", "main", str(target)],
                                capture_output=True, text=True, encoding="utf-8", check=False,
                            )
                            self.assertEqual(0, initialized.returncode, initialized.stderr)
                        if bmad_mode == "external":
                            external_config = target / "_bmad/custom/external.md"
                            external_config.parent.mkdir(parents=True)
                            external_config.write_text("Keep the external BMAD runtime.\n", encoding="utf-8")

                        installed, receipt = self.install(target, profile=profile)
                        self.assertEqual(0, installed.returncode, installed.stderr or installed.stdout)
                        self.assertEqual((profile, bmad_mode), (receipt["profile"], receipt["bmadMode"]))
                        manifest = json.loads((target / MARKER).read_text(encoding="utf-8"))
                        expected_overlays = {"archify-no-hardlink"}
                        if bmad_mode == "bundled":
                            expected_overlays.add("bmad-runner")
                        if profile == "group":
                            expected_overlays.add("codebase-wiki")
                        self.assertEqual(expected_overlays, set(manifest["overlays"]))
                        archify = manifest["overlays"]["archify-no-hardlink"]
                        for relative, record in archify["replaced"].items():
                            self.assertEqual(record["overlay_sha256"],
                                             hashlib.sha256((target / relative).read_bytes()).hexdigest())
                        status = self.status(target)
                        self.assertEqual(profile, status["profile"])
                        self.assertNotIn('syntax-context', status['capabilities'])
                        self.assertFalse((target / '.agents/gitlab-workspace-kit/scripts/syntax-context').exists())
                        self.assertFalse((target / '.agents/gitlab-workspace-kit/references/syntax-context.md').exists())
                        for tool in ('merge-reviewer', 'release-reviewer'):
                            self.assertFalse((target / '.agents/skills' / tool / 'scripts/_workflow_kit_syntax.py').exists())
                        expected_versions = {
                            "codebase-wiki": CURRENT_SOURCES["codebase-wiki"]["version"],
                            "merge-reviewer": CURRENT_SOURCES["merge-reviewer"]["version"],
                            "release-reviewer": CURRENT_SOURCES["release-reviewer"]["version"],
                        }
                        for skill, version in expected_versions.items():
                            self.assertEqual(version, status["upstreamVersions"][skill])
                        reviewer = json.loads((target / '.agents/skills/merge-reviewer/capabilities.json').read_text(encoding='utf-8'))
                        runner = json.loads((target / '.agents/gitlab-workspace-kit/runner-capabilities.json').read_text(encoding='utf-8'))
                        release = json.loads((target / '.agents/skills/release-reviewer/release-capabilities.json').read_bytes())
                        assert_retired_tools_absent(self, target, status)
                        if bmad_mode == "bundled":
                            self.assert_installed_wiki_doctor(target)
                        self.assertNotIn('ba_verification', runner)
                        for feature in ('verified_coverage_v5', 'compare_with', 'behavior_checks', 'structured_lockfiles'):
                            self.assertIs(reviewer['features'][feature], True)
                        for feature in ('rollout_review', 'review_history', 'release_candidates', 'evidence_completion_guard',
                                        'published_outcome_paging', 'published_network_log_paging'):
                            self.assertIs(release['features'][feature], True)
                        self.assertIs(reviewer['features']['no_fetch'], True)
                        self.assertIs(runner['review_launch_no_fetch'], True)
                        self.assertEqual("bmad-workflow" in status["capabilities"], bmad_mode == "bundled")

    def test_fresh_and_existing_wiki_installations_preserve_user_state(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-fresh-") as temporary:
            group = self.create_group(Path(temporary))
            result, installed = self.install(group)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            self.assertEqual(len(SKILLS), installed["skills"])
            self.assertTrue((group / "wiki/index.md").is_file())
            self.assertTrue((group / "wiki/log.md").is_file())
            self.assertIn("Keep this user text.", (group / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertTrue((group / ".agents/skills/personal-helper/SKILL.md").is_file())
            self.assertEqual("theme = 'user'\n", (group / ".codex/preferences.toml").read_text(encoding="utf-8"))
            self.assertEqual('{"local": true}\n', (group / ".local-work/config.json").read_text(encoding="utf-8"))
            self.assertEqual("- status: complete\n", (group / "docs/work/previous-work/workflow.md").read_text(encoding="utf-8"))
            self.assertEqual("old report\n", (group / "review-reports/previous/report.md").read_text(encoding="utf-8"))
            self.assertEqual("installed", self.status(group)["status"])
            self.assert_group_overlays(group)

        with tempfile.TemporaryDirectory(prefix="kit-existing-wiki-") as temporary:
            group = self.create_group(Path(temporary), wiki="# Existing Group Wiki\nCustom notes stay here.\n")
            wiki_before = {path.relative_to(group / "wiki").as_posix(): path.read_bytes()
                           for path in (group / "wiki").rglob("*") if path.is_file()}
            result, _ = self.install(group)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            wiki_after = {path.relative_to(group / "wiki").as_posix(): path.read_bytes()
                          for path in (group / "wiki").rglob("*") if path.is_file()}
            self.assertEqual(wiki_before, wiki_after)
            (group / "wiki/new-note.md").write_text("added after install\n", encoding="utf-8")
            update, _ = self.install(group)
            self.assertEqual(0, update.returncode, update.stderr or update.stdout)
            self.assertEqual("added after install\n", (group / "wiki/new-note.md").read_text(encoding="utf-8"))
            self.assertEqual("# Existing Group Wiki\nCustom notes stay here.\n", (group / "wiki/index.md").read_text(encoding="utf-8"))
            self.assert_group_overlays(group)

    def test_install_failure_at_first_middle_and_final_operation_rolls_back(self) -> None:
        for point in ("1", "8", "last"):
            with self.subTest(point=point), tempfile.TemporaryDirectory(prefix="kit-fail-fresh-") as temporary:
                group = self.create_group(Path(temporary))
                before = self.snapshot(group)
                env = os.environ.copy()
                env.update({"GITLAB_WORKSPACE_KIT_TESTING": "1", "GITLAB_WORKSPACE_KIT_TEST_FAIL_AFTER": point})
                result, _ = self.install(group, env=env)
                self.assertNotEqual(0, result.returncode)
                self.assertEqual(before, self.snapshot(group))
                self.assertEqual("missing", self.status(group)["status"])

    def test_failed_update_and_process_crash_restore_the_previous_install(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-fail-update-") as temporary:
            group = self.create_group(Path(temporary))
            result, _ = self.install(group)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            (group / "wiki/update-note.md").write_text("hand-edited wiki\n", encoding="utf-8")
            before = self.snapshot(group)
            marker_before = (group / MARKER).read_bytes()
            env = os.environ.copy()
            env.update({"GITLAB_WORKSPACE_KIT_TESTING": "1", "GITLAB_WORKSPACE_KIT_TEST_FAIL_AFTER": "last"})
            failed, _ = self.install(group, env=env, source="github")
            self.assertNotEqual(0, failed.returncode)
            self.assertEqual(before, self.snapshot(group))
            self.assertEqual(marker_before, (group / MARKER).read_bytes())
            self.assertEqual("installed", self.status(group)["status"])

        with tempfile.TemporaryDirectory(prefix="kit-crash-") as temporary:
            # The CLI records the resolved target in the transaction owner. Use
            # that same identity when calling the internal recovery helper; on
            # Windows the temporary path may differ in case or alias spelling.
            group = self.create_group(Path(temporary)).resolve()
            repo = group / 'consumer'; repo.mkdir()
            subprocess.run(['git', '-C', str(repo), 'init', '-q', '-b', 'master'], check=True)
            subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                            'commit', '--allow-empty', '-q', '-m', 'base'], check=True)
            before = self.snapshot(group)
            env = os.environ.copy()
            env.update({"GITLAB_WORKSPACE_KIT_TESTING": "1", "GITLAB_WORKSPACE_KIT_TEST_CRASH_AFTER": "4"})
            crashed, _ = self.install(group, env=env)
            self.assertEqual(86, crashed.returncode)
            spec = importlib.util.spec_from_file_location('kit_recovery_race_test', INSTALLER)
            installer = importlib.util.module_from_spec(spec); spec.loader.exec_module(installer)
            recover = installer._recover_transaction
            observed = []
            def writer_during_restore(*args):
                self.assertFalse((group / ".local-work/workspace.lock.json").exists())
                self.assertFalse((repo / ".git/local-work/workspace.lock.json").exists())
                observed.append(True)
                return recover(*args)
            before_status = self.snapshot(group)
            self.assertEqual('error', installer.inspect_status(group, VERSION)['status'])
            self.assertEqual(before_status, self.snapshot(group))
            with mock.patch.object(installer, '_recover_transaction', side_effect=writer_during_restore):
                with installer.KitInstallLock(group / installer.INSTALL_LOCK):
                    installer.recover_incomplete(group)
            self.assertTrue(observed, 'crash recovery uses installer ownership without development locks')
            self.assertEqual("missing", self.status(group)["status"])
            self.assertEqual(before, self.snapshot(group))
            self.assertFalse(any(path.name.startswith("kit-") for path in (group / ".gitlab-workspace/tool-installs").glob("*")))

    def test_modified_install_and_legacy_tools_block_updates_with_repair_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-local-change-") as temporary:
            group = self.create_group(Path(temporary))
            result, _ = self.install(group)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            skill_file = group / ".agents/skills/merge-reviewer/SKILL.md"
            skill_file.write_text(skill_file.read_text(encoding="utf-8") + "\nlocal edit\n", encoding="utf-8")
            blocked, error = self.install(group)
            self.assertNotEqual(0, blocked.returncode)
            self.assertIn("merge-reviewer", str(error).lower())
            self.assertEqual("error", self.status(group)["status"])

        with tempfile.TemporaryDirectory(prefix="kit-legacy-") as temporary:
            group = self.create_group(Path(temporary))
            old_skill = group / ".agents/skills/merge-reviewer"
            old_skill.mkdir()
            (old_skill / "SKILL.md").write_text("old installation\n", encoding="utf-8")
            (group / "wiki").mkdir()
            (group / "wiki/index.md").write_text("keep wiki\n", encoding="utf-8")
            blocked, error = self.install(group)
            self.assertNotEqual(0, blocked.returncode)
            self.assertIn(".agents/skills/merge-reviewer", str(error))
            status = self.status(group)
            self.assertEqual("needs-cleanup", status["status"])
            self.assertIn(".agents/skills/merge-reviewer", status["legacyPaths"])
            self.assertEqual("keep wiki\n", (group / "wiki/index.md").read_text(encoding="utf-8"))


    def test_local_directories_git_roots_subdirectories_and_worktrees_install_and_rollback(self) -> None:
        for archive, archive_format in ((ARCHIVE, "tar.xz"), (RELEASE_ZIP, "zip")):
            for location in ("directory", "repository", "nested", "worktree"):
                with self.subTest(format=archive_format, location=location), tempfile.TemporaryDirectory(prefix="kit-local-") as temporary:
                    root = Path(temporary).resolve()
                    seed = self.create_group(root / "seed", wiki="# Keep existing Wiki\n")
                    repo = root / "測試 Repo"
                    repo.mkdir()

                    def git(*args: str, cwd: Path = repo) -> str:
                        return subprocess.run(["git", "--no-optional-locks", "-C", str(cwd), *args],
                            capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()

                    git("init", "-b", "main")
                    (repo / "tracked.txt").write_text("committed\n", encoding="utf-8")
                    git("add", "tracked.txt")
                    git("-c", "user.name=Installer Test", "-c", "user.email=installer@example.invalid",
                        "-c", "core.hooksPath=", "-c", "commit.gpgsign=false", "commit", "-m", "Fixture")
                    target = seed
                    edit_root = repo
                    if location == "repository":
                        target = repo
                        shutil.copytree(seed, target, dirs_exist_ok=True)
                    elif location == "nested":
                        target = repo / "子資料夾"
                        shutil.copytree(seed, target)
                    elif location == "worktree":
                        target = root / "連結 Worktree"
                        git("worktree", "add", "--detach", str(target), "HEAD")
                        shutil.copytree(seed, target, dirs_exist_ok=True)
                        edit_root = target
                    (edit_root / "tracked.txt").write_text("staged edit\n", encoding="utf-8")
                    git("add", "tracked.txt", cwd=edit_root)
                    (edit_root / "tracked.txt").write_text("local unstaged edit\n", encoding="utf-8")
                    metadata = self.snapshot(repo / ".git")
                    before = self.snapshot(target)
                    self.assertEqual("missing", self.status(target)["status"])
                    result, installed = self.install(target, archive=archive, archive_format=archive_format)
                    self.assertEqual(0, result.returncode, installed)
                    self.assertEqual(len(SKILLS), installed["skills"])
                    self.assertEqual("installed", self.status(target)["status"])
                    self.assert_group_overlays(target)
                    after = self.snapshot(target)
                    result, repeated = self.install(target, archive=archive, archive_format=archive_format)
                    self.assertEqual(0, result.returncode, repeated)
                    self.assertEqual("unchanged", repeated["status"])
                    self.assertEqual(after, self.snapshot(target))
                    result, rolled_back = self.execute("rollback", target, installed["transaction"])
                    self.assertEqual(0, result.returncode, rolled_back)
                    self.assertEqual(before, self.snapshot(target))
                    self.assertEqual("missing", self.status(target)["status"])
                    self.assertEqual(metadata, self.snapshot(repo / ".git"))
                    self.assertEqual("local unstaged edit\n", (edit_root / "tracked.txt").read_text(encoding="utf-8"))

    def test_install_and_status_reject_missing_directories_and_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-invalid-target-") as temporary:
            root = Path(temporary)
            file = root / "file.txt"
            file.write_text("user content\n", encoding="utf-8")
            for target in (root / "missing", file):
                with self.subTest(target=target):
                    result, _ = self.install(target)
                    self.assertNotEqual(0, result.returncode)
                    result, _ = self.execute("status", target, "--expected-version", VERSION)
                    self.assertNotEqual(0, result.returncode)
            self.assertEqual("user content\n", file.read_text(encoding="utf-8"))
            self.assertEqual([file], list(root.iterdir()))

    def test_unicode_space_and_windows_parent_alias_resolve_to_same_group(self) -> None:
        with tempfile.TemporaryDirectory(prefix="kit-alias-") as temporary:
            group = self.create_group(Path(temporary))
            alias_parent = group / "alias"
            alias_parent.mkdir()
            alias = alias_parent / ".."
            self.assertEqual("missing", self.status(alias)["status"])
            result, _ = self.install(alias)
            self.assertEqual(0, result.returncode, result.stderr or result.stdout)
            self.assertEqual("installed", self.status(group)["status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

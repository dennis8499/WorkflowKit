"""Record only an observed passing test, never a skip or a suite-level inference."""
import json
import os
from pathlib import Path
import sys
import unittest
import zipfile

import upstream_evidence as evidence

ROOT = Path(__file__).resolve().parents[1]
CHECK = 'kit.repeat-install/v1'
CASE = 'standalone_release_test.StandaloneReleaseTests.test_unpacked_release_installs_without_extension_or_original_archive'


class ObservedResult(unittest.TextTestResult):
    observed = False

    def addSuccess(self, test):
        super().addSuccess(test)
        if test.id() == CASE:
            self.observed = True


# The installed CLI smoke, overlay tests and both profile/payload checks always run.
DUPLICATES = {
    "merge-reviewer": ("MergeReviewer",
        "reviewer_sessions_integration_test.InstalledReviewerSessionTests."
        "test_installed_merge_check_rejects_own_impact_source_mismatch_and_preserves_the_request"),
    "release-reviewer": ("ReleaseReviewer",
        "release_reviewer_integration_test.ReleaseReviewerIntegrationTests."
        "test_installed_release_inventory_records_api_config_and_table"),
}


def reusable_cases(root):
    if os.environ.get("RELEASE_REUSE") == "0":
        return {}
    if not (os.environ.get("RELEASE_EVIDENCE_TOKEN") or os.environ.get("RELEASE_PREVIEW_DIR")):
        return {}
    sources = json.loads((root / "resources/offline-tools/source-snapshots.json").read_bytes())["sources"]
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    reused = {}
    with zipfile.ZipFile(root / f"dist/gitlab-workspace-kit-{version}.zip") as archive:
        for tool, (repo, case) in DUPLICATES.items():
            pin = sources[tool]
            kind = pin["sourceKind"]
            if kind not in ("official-release", "local-candidate") or pin["dirty"] is not False:
                continue
            expected = pin["archiveSha256"]
            if evidence.digest(archive.read("workflow-kit/sources/" + pin["filename"])) != expected:
                raise evidence.IntegrityError("unverified source archive: " + tool)
            # A changed overlay needs the real installed test, even on the same version.
            for directory in ("payload", "repository-payload"):
                prefix = f"workflow-kit/{directory}/.agents/skills/{tool}/"
                files = {path[len(prefix):]: evidence.digest(archive.read(path))
                         for path in archive.namelist() if path.startswith(prefix)}
                if files != pin["files"]:
                    break
            else:
                receipt = evidence.lookup(repo, pin["version"], {f"{tool}-{pin['version']}.zip": expected},
                                          pin["commit"], candidate=kind == "local-candidate")
                if receipt:
                    reused[case] = receipt
    return reused


def apply_evidence(suite, reused):
    """Preserve unittest's class/module fixtures and report every substitution."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            apply_evidence(item, reused)
        elif item.id() in reused:
            receipt = reused[item.id()]
            reason = "reused " + json.dumps(receipt, sort_keys=True)
            method = getattr(item, item._testMethodName)
            # Only decorate this instance, never the underlying test class.
            setattr(item, item._testMethodName, unittest.skip(reason)(lambda method=method: method()))


def main():
    try:
        reused = reusable_cases(ROOT)
    finally:
        os.environ.pop("RELEASE_EVIDENCE_TOKEN", None)
    sys.path.insert(0, str(ROOT))
    suite = unittest.defaultTestLoader.discover(str(ROOT / "test/release"), pattern="*_test.py")
    apply_evidence(suite, reused)
    result = unittest.TextTestRunner(verbosity=2, resultclass=ObservedResult).run(suite)
    if not result.wasSuccessful() or not result.testsRun:
        return 1
    if result.observed and os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as stream:
            print("RELEASE_OBSERVED_CHECK=" + CHECK, file=stream)
    print("Reusable check:", CHECK if result.observed else "not observed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

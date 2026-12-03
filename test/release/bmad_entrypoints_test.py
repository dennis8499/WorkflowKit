"""The simplified entry layer is kit-owned and does not replace native BMAD."""
from __future__ import annotations

import importlib.util
import json
import posixpath
import re
from pathlib import Path
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('bmad_entry_builder', ROOT / 'scripts/build-workflow-kit.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class BmadEntrypointsTests(unittest.TestCase):
    def test_packaged_entries_share_the_same_registry_and_keep_native_pins(self):
        registry_path = ROOT / 'resources/workflow-kit/common/references/bmad-entrypoints.json'
        registry = json.loads(registry_path.read_text(encoding='utf-8'))
        self.assertEqual('workflowkit-bmad-entrypoints/v1', registry['schema'])
        self.assertEqual(['goal', 'plan', 'build', 'verify', 'project'], [entry['id'] for entry in registry['entries']])
        self.assertEqual(3, len(registry['operations']))
        files = builder.kit_skill_files()
        self.assertTrue({'.agents/skills/wk-' + entry['id'] + '/SKILL.md' for entry in registry['entries']} <= files.keys())
        self.assertFalse(any(path.startswith('.agents/skills/bmad-') for path in files))
        self.assertEqual('6.12.4', next(source['version'] for source in builder.PINNED_SOURCES if source['id'] == 'bmad-method'))
        workspace_registry = ROOT.parent / 'GitlabWorkSpace/resources/bmad/entrypoints.json'
        if workspace_registry.is_file():
            self.assertEqual(registry, json.loads(workspace_registry.read_text(encoding='utf-8')))

    def test_installed_profiles_route_mr_readiness_and_require_explicit_output_style(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        with zipfile.ZipFile(ROOT / f"dist/gitlab-workspace-kit-{version}.zip") as archive:
            for prefix, profile in (("payload", "group"), ("repository-payload", "repository")):
                kit = f"workflow-kit/{prefix}/.agents/gitlab-workspace-kit"
                with self.subTest(profile=profile):
                    entry = archive.read(f"{kit}/group-instructions.md").decode("utf-8")
                    self.assertRegex(entry, r"\x60\$commit-reviewer\x60[^.\n]*MR readiness")
                    self.assertRegex(entry, r"\x60\$merge-reviewer\x60[^.\n]*base/head")
                    self.assertRegex(entry, r"\x60\$release-reviewer\x60[^.\n]*deployment")
                    for name in ("profile.md", f"references/workflow-{profile}.md"):
                        policy = archive.read(f"{kit}/{name}").decode("utf-8")
                        self.assertIn("own presentation by default", policy)
                        self.assertRegex(policy, r"Load \x60output-style\x60 only when the user explicitly requests or selects")
                    for name in ("goal", "plan", "build", "verify", "project"):
                        parent = f"workflow-kit/{prefix}/.agents/skills/wk-{name}"
                        entry = archive.read(f"{parent}/SKILL.md").decode("utf-8")
                        link = re.search(r"\]\(([^)]+bmad-execution\.md)\)", entry)
                        self.assertIsNotNone(link, name)
                        rules = posixpath.normpath(posixpath.join(parent, link.group(1)))
                        self.assertEqual(f"{kit}/references/bmad-execution.md", rules)
                        self.assertIn(b"bmad-entrypoints.json", archive.read(rules))
                        self.assertIn(f"{kit}/references/bmad-entrypoints.json", archive.namelist())

    def test_external_profiles_keep_the_router_but_do_not_claim_verified_native_capabilities(self):
        version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        with zipfile.ZipFile(ROOT / f'dist/gitlab-workspace-kit-{version}.zip') as archive:
            manifest = json.loads(archive.read('workflow-kit/manifest.json'))
        for profile in ('group', 'repository'):
            bundled = manifest['profiles'][profile]
            self.assertIn('bmad-entrypoints', bundled['capabilities'])
            external = bundled['variants']['external']
            self.assertNotIn('bmad-workflow', external['capabilities'])
            self.assertNotIn('bmad-entrypoints', external['capabilities'])
            self.assertTrue({'wk-goal', 'wk-plan', 'wk-build', 'wk-verify', 'wk-project'} <= set(external['skills']))
            self.assertFalse(any(name.startswith('bmad-') for name in external['skills']))


if __name__ == '__main__':
    unittest.main()

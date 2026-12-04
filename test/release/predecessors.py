"""Share verified historical files across the installed-package tests."""
import importlib.util
import os
from pathlib import Path
import tempfile


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('predecessor_fixtures', ROOT / 'scripts/predecessor_fixtures.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
cache = tempfile.TemporaryDirectory(prefix='wk-pre-')
fixtures = module.Fixtures(ROOT, Path(cache.name))


def zip_assets(version):
    override = os.environ.get('WORKFLOW_KIT_TEST_PREDECESSOR_FIXTURE')
    if override and version == os.environ.get('WORKFLOW_KIT_TEST_PREDECESSOR_VERSION'):
        return fixtures.zip_assets(version, Path(override))
    return fixtures.zip_assets(version)

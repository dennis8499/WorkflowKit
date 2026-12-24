"""Run the standalone package's release and migration regressions."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

if __name__ == '__main__':
    env = os.environ.copy()
    env.pop("RELEASE_EVIDENCE_TOKEN", None)
    for command in (
        ['scripts/build-workflow-kit.py'],
        ['scripts/verify-release.py'],
        ['scripts/verified_tests.py'],
        ['scripts/test_release_ci.py', '-v'],
    ):
        result = subprocess.run([sys.executable, '-X', 'utf8', '-B', *command], cwd=ROOT,
                                env=None if command[0] == 'scripts/verified_tests.py' else env)
        if result.returncode:
            raise SystemExit(result.returncode)

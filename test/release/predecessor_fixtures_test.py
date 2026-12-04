"""Smoke-test both storage formats and reject incomplete historical checkouts."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from predecessors import ROOT, module


class PredecessorFixturesTests(unittest.TestCase):
    def test_historical_fixtures_match_their_archived_bytes(self):
        with tempfile.TemporaryDirectory(prefix='wk-fixtures-') as temporary:
            fixtures = module.Fixtures(ROOT, Path(temporary))
            for version, filename in (('1.1.0', 'workflow-kit.tar.xz'),
                                      ('1.12.7', 'gitlab-workspace-kit-1.12.7.zip'),
                                      ('1.13.0', 'installer.py')):
                with self.subTest(version=version, filename=filename):
                    path = fixtures.historical(version, filename)
                    self.assertEqual(fixtures.index['historical'][version][filename],
                                     hashlib.sha256(path.read_bytes()).hexdigest())
                    self.assertEqual(path, fixtures.historical(version, filename))

    def test_missing_or_changed_historical_blob_fails_before_execution(self):
        with tempfile.TemporaryDirectory(prefix='wk-fixtures-') as temporary:
            cache = Path(temporary)
            fixtures = module.Fixtures(ROOT, cache)
            commit = fixtures.index['historicalCommit']
            fixtures.index['historicalCommit'] = '0' * 40
            with self.assertRaisesRegex(ValueError, 'Missing local Git fixture'):
                fixtures.historical('1.1.0', 'installer.py')
            fixtures.index['historicalCommit'] = commit
            fixtures.index['historical']['1.1.0']['installer.py'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'fixture checksum differs'):
                fixtures.historical('1.1.0', 'installer.py')
            self.assertFalse((cache / 'historical').exists())

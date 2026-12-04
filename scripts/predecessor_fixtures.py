"""Materialize verified migration fixtures from local Git or a frozen ZIP."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile


INDEX = Path('test/fixtures/predecessors.json')
SCHEMA = 'workflowkit-test-predecessors/v1'
COMMIT = re.compile(r'[0-9a-f]{40}')
VERSION = re.compile(r'\d+\.\d+\.\d+')


def fixture_path(version):
    if not VERSION.fullmatch(version):
        raise ValueError(f'Invalid predecessor version: {version}')
    return INDEX.parent / f'workflow-kit-{version}'


def zip_name(version):
    return f'gitlab-workspace-kit-{version}.zip'


def read_index(root):
    path = root / INDEX
    if not path.exists():
        return {'schema': SCHEMA, 'historical': {}, 'official': {}, 'rebuild': {}}
    value = json.loads(path.read_bytes())
    if value['schema'] != SCHEMA:
        raise ValueError('Unknown predecessor fixture index')
    return value


def git_object(root, *arguments):
    return subprocess.run(['git', '--no-replace-objects', '-C', str(root), *arguments],
                          env=dict(os.environ, GIT_NO_LAZY_FETCH='1'), capture_output=True, check=True).stdout


def committed_blob(root, commit, relative):
    if not COMMIT.fullmatch(commit):
        raise ValueError(f'Invalid fixture commit: {commit}')
    try:
        return git_object(root, 'cat-file', 'blob', f'{commit}:{relative.as_posix()}')
    except subprocess.CalledProcessError as error:
        raise ValueError(f'Missing local Git fixture {commit}:{relative.as_posix()}. '
                         'Make the pinned commit and blob available before running the full suite.') from error


def verify(data, expected, label):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'Predecessor fixture checksum differs: {label}')
    return data


def read_installer(package, installer_digest=None):
    with zipfile.ZipFile(package) as archive:
        data = archive.read('workflow-kit/install.py')
    return verify(data, installer_digest, package) if installer_digest else data


class Fixtures:
    def __init__(self, root: Path, cache: Path):
        self.root = root
        self.cache = cache
        self.index = read_index(root)

    def historical(self, version, filename):
        relative = fixture_path(version)
        if filename not in ('installer.py', 'workflow-kit.tar.xz', zip_name(version)):
            raise ValueError(f'Unknown predecessor fixture member: {filename}')
        expected = self.index['historical'][version][filename]
        target = self.cache / 'historical' / version / filename
        if not target.exists():
            label = relative / filename
            data = committed_blob(self.root, self.index['historicalCommit'], label)
            verify(data, expected, label.as_posix())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return target

    def rebuild(self, version):
        commit = self.index['rebuild'][version]
        if not COMMIT.fullmatch(commit):
            raise ValueError(f'Invalid predecessor rebuild commit: {commit}')
        work = self.cache / 'rebuild' / version
        package = work / 'dist' / zip_name(version)
        installer = work / 'dist' / f'workflowkit-installer-{version}.py'
        if not package.is_file() or not installer.is_file():
            work.mkdir(parents=True, exist_ok=True)
            source = work.parent / f'{version}-source.zip'
            git_object(self.root, 'archive', '--format=zip', f'--output={source}', commit,
                       '.gitattributes', 'VERSION', 'README.md', 'scripts', 'resources')
            with zipfile.ZipFile(source) as exported:
                exported.extractall(work)
            source.unlink()
            result = subprocess.run([sys.executable, '-X', 'utf8', '-B', 'scripts/build-workflow-kit.py'],
                                    cwd=work, capture_output=True, text=True, encoding='utf-8')
            if result.returncode:
                raise ValueError(f'Predecessor {version} rebuild failed: {result.stderr or result.stdout}')
        data = installer.read_bytes()
        if read_installer(package) != data:
            raise ValueError(f'Predecessor {version} rebuilt installer differs from the package')
        if version == '1.13.1':
            committed = committed_blob(self.root, commit, Path('resources/workflow-kit-installer.py'))
            if data != committed:
                raise ValueError(f'Predecessor {version} rebuilt installer differs from {commit}')
        return package, installer

    def zip_assets(self, version, override=None):
        relative = fixture_path(version) / zip_name(version)
        if override is not None:
            metadata = override / 'provenance.json'
            record = json.loads(metadata.read_bytes()) if metadata.is_file() else {}
            package = override / relative.name
            expected = record.get('archiveSha256')
            if expected:
                verify(package.read_bytes(), expected, package)
            destination = self.cache / 'override' / version
        elif version in self.index['official']:
            record = self.index['official'][version]
            destination = self.cache / 'official' / version
            package = destination / relative.name
            if not package.exists():
                archived_at = record.get('commit')
                data = (committed_blob(self.root, archived_at, relative) if archived_at
                        else (self.root / relative).read_bytes())
                verify(data, record['archiveSha256'], relative)
                destination.mkdir(parents=True, exist_ok=True)
                package.write_bytes(data)
        elif version in self.index['rebuild']:
            return self.rebuild(version)
        else:
            return self.historical(version, relative.name), self.historical(version, 'installer.py')

        data = read_installer(package, record.get('installerSha256'))
        if override is not None and (override / 'installer.py').is_file():
            if data != (override / 'installer.py').read_bytes():
                raise ValueError(f'Predecessor override installer differs from the package: {package}')
        destination.mkdir(parents=True, exist_ok=True)
        installer = destination / 'installer.py'
        if not installer.exists() or installer.read_bytes() != data:
            installer.write_bytes(data)
        return package, installer

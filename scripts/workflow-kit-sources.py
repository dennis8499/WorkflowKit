"""Freeze reviewed local sources, or check them without writing any files."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import io
import json
import os
import pprint
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / 'resources/offline-tools/source-snapshots.json'
REPOS = {'codebase-wiki': 'code-base-llm-wiki',
         'merge-reviewer': 'MergeReviewer', 'release-reviewer': 'ReleaseReviewer',
         'security-reviewer': 'SecurityReviewer',
         'bmad-method': 'BMAD-METHOD'}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_source_text(tool: str, name: str, data: bytes) -> bytes:
    """Normalize checkout line endings except for hash-pinned bundled files."""
    if tool == 'codebase-wiki' and (
        name.startswith('.agents/skills/codebase-wiki/vendor/archify/')
        or name == '.agents/skills/codebase-wiki/vendor/archify-manifest.json'
    ):
        return data
    is_text = Path(name).suffix.lower() in ('.md', '.py', '.yaml', '.yml', '.json', '.txt', '.toml')
    is_windows_lease = tool in ('merge-reviewer', 'release-reviewer') and Path(name).suffix.lower() in ('.cs', '.ps1')
    return data.replace(b'\r\n', b'\n') if is_text or is_windows_lease or Path(name).name == 'VERSION' else data


def archive_root(tool: str, version: str, pin: dict) -> str:
    """Keep the Wiki archive root in step with its upstream version."""
    if tool == 'codebase-wiki':
        return f'codebase-llm-wiki-codex-{version}'
    return pin.get('root', '')


def builder_capabilities(tree: ast.Module) -> list[str]:
    assignment = next(node for node in ast.walk(tree) if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == 'capabilities' for target in node.targets))
    return sorted(ast.literal_eval(assignment.value.args[0]))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def local_entries(tool: str, repo: Path) -> tuple[str, dict[str, bytes]]:
    if tool == 'bmad-method':
        metadata = json.loads((ROOT / 'resources/bmad/source.json').read_text(encoding='utf-8'))
        info = git_info(repo)
        if info['commit'] != metadata['commit'] or info['dirty']:
            raise ValueError('Pinned BMAD source checkout must match its official commit and have no tracked edits')
        source_archive_path = ROOT / 'resources/offline-tools/sources' / metadata['officialArchive']
        if digest(source_archive_path.read_bytes()) != metadata['officialArchiveSha256']:
            raise ValueError('Official BMAD source archive SHA-256 differs from provenance metadata')
        raw = subprocess.check_output(['git', '-c', f'safe.directory={repo.resolve()}', '-C', str(repo),
                                       'archive', '--format=zip', f"--prefix=BMAD-METHOD-{metadata['version']}/", 'HEAD'])
        if raw != source_archive_path.read_bytes():
            raise ValueError('Official BMAD source archive differs from the exact pinned Git tree')
        payload_path = ROOT / 'resources/offline-tools/sources' / metadata['codexArchive']
        if digest(payload_path.read_bytes()) != metadata['codexArchiveSha256']:
            raise ValueError('Official BMAD Codex payload SHA-256 differs from provenance metadata')
        with zipfile.ZipFile(payload_path) as archive:
            payload = {info.filename[len(f"{metadata['codexArchive'][:-4]}/"):]: archive.read(info)
                       for info in archive.infolist() if not info.is_dir() and
                       info.filename.startswith(f"{metadata['codexArchive'][:-4]}/")}
        return metadata['version'], payload
    if tool == 'codebase-wiki':
        release = load_module('wiki_release_sources', repo / 'tools/release.py')
        version = release.read_version(repo)
        return version, dict(release.package_entries(repo, release.package_files(repo, 'codex'), 'codex', version))
    directory = repo / f'skills/{tool}'
    if not directory.is_dir():
        raise ValueError(f'Missing local source: {directory}')
    entries = {}
    for path in sorted(directory.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'Symlink in local source: {path}')
        if not path.is_file() or '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
            continue
        name = path.relative_to(directory).as_posix()
        data = path.read_bytes()
        # Match release source text across platforms while preserving pinned bundle bytes.
        data = normalize_source_text(tool, name, data)
        entries[name] = data
    version_path = repo / f'skills/{tool}/VERSION'
    version = version_path.read_text(encoding='utf-8').strip()
    return version, entries


def git_info(repo: Path) -> dict:
    def git(*args):
        return subprocess.check_output(['git', '-c', f'safe.directory={repo.resolve()}', '-C', str(repo), *args],
                                       text=True, encoding='utf-8').strip()
    return {'commit': git('rev-parse', 'HEAD'), 'dirty': bool(git('status', '--porcelain'))}


def archive_entries(record: dict, archive_path: Path | None = None) -> dict[str, bytes]:
    name = record['filename']
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.zip', name):
        raise ValueError(f'Invalid pinned archive name: {name}')
    if archive_path is None:
        archive_path = ROOT / 'resources/offline-tools/sources' / name
    if digest(archive_path.read_bytes()) != record['archiveSha256']:
        raise ValueError(f'Pinned source hash changed: {archive_path.name}')
    prefix = record['entryRoot'] + '/' if record['entryRoot'] else ''
    with zipfile.ZipFile(archive_path) as archive:
        return {info.filename[len(prefix):]: archive.read(info) for info in archive.infolist()
                if not info.is_dir() and info.filename.startswith(prefix)}


def verify_bmad_source(record: dict) -> dict[str, str]:
    metadata = json.loads((ROOT / 'resources/bmad/source.json').read_text(encoding='utf-8'))
    if ((metadata.get('commit'), metadata.get('version'), metadata.get('codexArchive'), metadata.get('codexArchiveSha256'))
            != (record['commit'], record['version'], record['filename'], record['archiveSha256'])):
        raise ValueError('BMAD upstream pin differs from its official provenance record')
    archive_path = ROOT / 'resources/offline-tools/sources' / metadata['officialArchive']
    raw = archive_path.read_bytes()
    if digest(raw) != metadata['officialArchiveSha256']:
        raise ValueError('Official BMAD source archive hash differs from its pin')
    prefix = f"BMAD-METHOD-{metadata['version']}/"
    rows: dict[str, str] = {}
    links = []
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if archive.comment.decode('ascii') != metadata['commit']:
            raise ValueError('Official BMAD source archive is not bound to the pinned Git commit')
        for info in archive.infolist():
            if info.is_dir():
                continue
            if not info.filename.startswith(prefix):
                raise ValueError('Official BMAD source contains an entry outside its pinned root')
            relative = info.filename[len(prefix):]
            if not relative or relative in rows:
                raise ValueError('Official BMAD source contains duplicate or empty paths')
            mode = info.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                links.append(relative)
            rows[relative] = digest(archive.read(info))
    if sorted(links) != metadata.get('sourceSymlinks'):
        raise ValueError('Official BMAD source link inventory differs from its pin')
    tree_sha = digest(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode())
    if (tree_sha, len(rows), rows.get('uv.lock')) != (
            metadata['sourceTreeSha256'], metadata['sourceFileCount'], metadata['lockfileSha256']):
        raise ValueError('Official BMAD source tree or lockfile digest differs from its pin')
    payload_path = ROOT / 'resources/offline-tools/sources' / metadata['codexArchive']
    if digest(payload_path.read_bytes()) != metadata['codexArchiveSha256']:
        raise ValueError('Official BMAD derived Codex archive hash differs from its pin')
    with zipfile.ZipFile(payload_path) as archive:
        payload = {info.filename[len(f"{metadata['codexArchive'][:-4]}/"):]: digest(archive.read(info))
                   for info in archive.infolist() if not info.is_dir() and
                   info.filename.startswith(f"{metadata['codexArchive'][:-4]}/")}
    if (digest(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()) != metadata['codexTreeSha256']
            or len(payload) != metadata['codexFileCount']):
        raise ValueError('Official BMAD derived Codex file manifest differs from its pin')
    wheels = {name.removeprefix('_bmad/_workflowkit_wheels/'): value for name, value in payload.items()
              if name.startswith('_bmad/_workflowkit_wheels/')}
    if wheels != {name: record['wheelSha256'] for name, record in metadata['dependencyWheels'].items()}:
        raise ValueError('BMAD bundled Python wheel inventory differs from its pin')
    return {'sourceArchiveSha256': metadata['officialArchiveSha256'],
            'sourceTreeSha256': metadata['sourceTreeSha256'], 'lockfileSha256': metadata['lockfileSha256'],
            'dependencyWheelsSha256': digest(json.dumps(wheels, sort_keys=True, separators=(',', ':')).encode())}


def workspace_files(root: Path) -> dict[str, str]:
    builder = load_module('kit_workspace_tree', Path(__file__).with_name('build-workflow-kit.py'))
    base = root / 'resources/workflow-kit'
    try:
        builder.filesystem_path(base).lstat()
    except FileNotFoundError:
        return {}
    files = {}
    for relative, path in builder.regular_tree_files(base):
        if '__pycache__' not in relative.parts and path.suffix not in ('.pyc', '.pyo', '.zip'):
            files['resources/workflow-kit/' + relative.as_posix()] = digest(path.read_bytes())
    return files


def pin_assignment(tree: ast.Module) -> ast.Assign:
    return next(node for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == 'PINNED_SOURCES' for target in node.targets))


def candidate_filename(tool: str, version: str, commit: str) -> str:
    basename = 'codebase-llm-wiki-codex' if tool == 'codebase-wiki' else tool
    return f'{basename}-{version}-candidate-{commit[:12]}.zip'


def check_snapshot(snapshot: dict, tree: ast.Module, source_repos: dict[str, Path], staged: dict[str, Path]) -> dict:
    pins = {pin['id']: pin for pin in ast.literal_eval(pin_assignment(tree).value)}
    if set(pins) != set(REPOS) or set(pins) != set(snapshot['sources']):
        raise ValueError('Source snapshot inventory differs from the required builder pins')
    capabilities = builder_capabilities(tree)
    if snapshot.get('capabilities') != {'group': capabilities, 'repository': capabilities}:
        raise ValueError('Builder capabilities differ from the reviewed feature inventory')
    actual_files = workspace_files(ROOT)
    expected_files = snapshot.get('workspaceFiles', {})
    if actual_files != expected_files:
        changed = sorted(name for name in actual_files.keys() | expected_files.keys()
                         if actual_files.get(name) != expected_files.get(name))
        raise ValueError(f'Workspace overlay or profile drift: {changed}')
    results = []
    for tool, record in snapshot['sources'].items():
        pin = pins[tool]
        if (pin['version'], pin['sha256'], pin['filename']) != (record['version'], record['archiveSha256'], record['filename']):
            raise ValueError(f'{tool}: builder pins differ from reviewed source snapshot')
        if record.get('sourceKind') == 'local-candidate':
            commit = record['commit']
            if (not re.fullmatch(r'[0-9a-f]{40}', commit) or record['dirty'] is not False
                    or record['filename'] != candidate_filename(tool, pin['version'], commit)
                    or pin['asset'] != record['filename']):
                raise ValueError(f'{tool}: candidate archive identity differs from its pinned commit')
        archived = archive_entries(record, staged.get(tool))
        hashes = {name: digest(data) for name, data in sorted(archived.items())}
        if hashes != record['files']:
            raise ValueError(f'{tool}: archive payload differs from frozen source snapshot')
        if digest(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()) != record['treeSha256']:
            raise ValueError(f'{tool}: source tree digest differs')
        bmad_metadata = verify_bmad_source(record) if tool == 'bmad-method' else {}
        if any(record.get(key) != value for key, value in bmad_metadata.items()):
            raise ValueError('BMAD source archive, source tree or package lockfile differs from the snapshot')
        if tool in source_repos:
            version, local = local_entries(tool, source_repos[tool])
            differences = sorted(name for name in set(local) | set(archived) if local.get(name) != archived.get(name))
            if version != record['version'] or differences:
                raise ValueError(f'{tool}: local source drift (version={version}, files={differences})')
        results.append({'tool': tool, 'version': record['version'], 'files': len(hashes),
                        'sourceDirty': record['dirty'], 'archiveSha256': record['archiveSha256'],
                        **bmad_metadata, 'status': 'PASS'})
    return {'ok': True, 'schema': 'GitLabWorkspaceSourceCheck/v1', 'localCompared': bool(source_repos), 'sources': results,
            'workspaceFilesChecked': len(actual_files), 'capabilities': snapshot['capabilities']}


def check(source_repos: dict[str, Path] | None = None) -> dict:
    snapshot = json.loads(SNAPSHOTS.read_text(encoding='utf-8'))
    tree = ast.parse((ROOT / 'scripts/build-workflow-kit.py').read_text(encoding='utf-8'))
    return check_snapshot(snapshot, tree, source_repos or {}, {})


def candidate_entries(tool: str, repo: Path, commit: str, destination: Path, checked_path) -> tuple[str, dict[str, bytes]]:
    git = ['git', '--no-replace-objects', '-C', str(repo)]
    environment = dict(os.environ, GIT_NO_LAZY_FETCH='1')
    resolved = subprocess.check_output([*git, 'rev-parse', '--quiet', '--verify', f'{commit}^{{commit}}'],
                                       env=environment, text=True).strip()
    if resolved != commit:
        raise ValueError(f'{tool}: candidate must identify a commit in the local repository')
    exported = destination.with_suffix('.zip')
    subprocess.run([*git, 'archive', '--format=zip', f'--output={exported}', commit],
                   env=environment, check=True)
    destination.mkdir()
    with zipfile.ZipFile(exported) as archive:
        for member in archive.infolist():
            relative = checked_path(member.filename.removesuffix('/'))
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError(f'{tool}: link in candidate source: {relative}')
        archive.extractall(destination)
    return local_entries(tool, destination)


def freeze(selected_tools: list[str] | None = None, *, candidates: dict[str, str] | None = None,
           source_repos: dict[str, Path] | None = None) -> dict:
    candidates = candidates or {}
    if candidates and (selected_tools or 'bmad-method' in candidates
                       or any(not re.fullmatch(r'[0-9a-f]{40}', sha) for sha in candidates.values())):
        raise ValueError('Candidate freezing requires a full commit SHA for each explicitly selected local Skill')
    selected = set(candidates or selected_tools or REPOS)
    if selected - REPOS.keys():
        raise ValueError('Unknown upstream source selection')
    source_repos = source_repos or {}
    if missing := selected - {'bmad-method'} - source_repos.keys():
        raise ValueError('Specify --source-repo TOOL=PATH for: ' + ', '.join(sorted(missing)))
    if extra := source_repos.keys() - selected:
        raise ValueError('Source paths supplied for unselected tools: ' + ', '.join(sorted(extra)))
    builder_path = ROOT / 'scripts/build-workflow-kit.py'
    builder = load_module('kit_sources_builder', builder_path)
    previous = json.loads(SNAPSHOTS.read_text(encoding='utf-8')) if SNAPSHOTS.exists() else {}
    records = dict(previous.get('sources', {}))
    pins = {record['id']: dict(record) for record in builder.PINNED_SOURCES}
    archive_dir = ROOT / 'resources/offline-tools/sources'
    with tempfile.TemporaryDirectory(prefix='.source-freeze-', dir=archive_dir) as temporary:
        stage = Path(temporary)
        staged = {}
        for tool, repo_name in REPOS.items():
            if tool not in selected:
                if tool not in records:
                    raise ValueError(f'Unselected source has no frozen snapshot: {tool}')
                continue
            pin = pins[tool]
            commit = candidates.get(tool)
            if commit:
                with tempfile.TemporaryDirectory(prefix='wk-src-') as checkout:
                    version, entries = candidate_entries(tool, source_repos[tool], commit, Path(checkout) / 'source',
                                                         builder.checked_path)
            elif tool == 'bmad-method':
                metadata = json.loads((ROOT / 'resources/bmad/source.json').read_text(encoding='utf-8'))
                version = metadata['version']
                prefix = Path(metadata['codexArchive']).stem
                entries = archive_entries({'filename': metadata['codexArchive'], 'entryRoot': prefix,
                                           'archiveSha256': metadata['codexArchiveSha256']})
                if tool in source_repos and local_entries(tool, source_repos[tool]) != (version, entries):
                    raise ValueError('Selected BMAD checkout differs from the pinned archive')
                pin.update(version=version, root=prefix, filename=metadata['codexArchive'])
            else:
                version, entries = local_entries(tool, source_repos[tool])
            previous_record = records.get(tool)
            protected = previous_record and (previous_record['sourceKind'] == 'local-candidate' or
                                             (previous_record['sourceKind'] == 'official-release'
                                              and version == previous_record['version']))
            if protected and not commit:
                if version != previous_record['version'] or archive_entries(previous_record) != entries:
                    raise ValueError(f"{tool}: existing {previous_record['version']} is frozen. Use --candidate-source TOOL=SHA.")
                continue
            if not re.fullmatch(r'\d+\.\d+\.\d+', version):
                raise ValueError(f'{tool}: invalid source version {version!r}')
            if commit:
                filename = candidate_filename(tool, version, commit)
                if previous_record and previous_record['filename'] == filename and previous_record['commit'] != commit:
                    raise ValueError(f'{tool}: candidate filename is already bound to another commit')
            elif pin['version'] == version:
                filename = pin['filename']
            else:
                filename = (f'codebase-llm-wiki-codex-{version}.zip' if tool == 'codebase-wiki'
                            else f'{tool}-{version}.zip')
            prefix = archive_root(tool, version, pin) or tool
            archive = archive_dir / filename
            source = archive
            matches = False
            if archive.exists():
                matches = archive_entries({'filename': filename, 'entryRoot': prefix,
                                           'archiveSha256': digest(archive.read_bytes())}) == entries
                if not matches:
                    raise ValueError(f'{tool}: existing source archive conflicts with {filename}. '
                                     'Use --candidate-source TOOL=SHA for different contents.')
            if not matches:
                source = stage / filename
                builder.make_zip({f'{prefix}/{name}': data for name, data in entries.items()}, source)
                staged[tool] = source

            archive_sha = digest(source.read_bytes())
            hashes = {name: digest(data) for name, data in sorted(entries.items())}
            if commit:
                identity = {'commit': commit, 'dirty': False}
                kind = 'local-candidate'
            elif tool == 'bmad-method':
                identity = {'commit': metadata['commit'], 'dirty': False}
                kind = 'official-cli-snapshot'
            else:
                identity = git_info(source_repos[tool])
                kind = 'local-snapshot'
            record = {'repository': repo_name, 'version': version, 'filename': filename, 'entryRoot': prefix,
                      'sourceKind': kind, **identity, 'archiveSha256': archive_sha,
                      'treeSha256': digest(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()),
                      'files': hashes}
            records[tool] = record
            asset = 'codebase-llm-wiki-codex.zip' if tool == 'codebase-wiki' and not commit else filename
            pin.update(version=version, filename=filename, sha256=archive_sha, asset=asset)
            if tool == 'bmad-method':
                record.update(verify_bmad_source(record))
            if tool == 'release-reviewer':
                rows = [[name, hashes[name]] for name in sorted(hashes, key=lambda value: value.encode('utf-8'))]
                payload_sha = digest(json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
                record['payloadSha256'] = payload_sha
                pin['payload_sha256'] = payload_sha
            if tool == 'codebase-wiki':
                pin['root'] = prefix

        source_text = builder_path.read_text(encoding='utf-8')
        assignment = pin_assignment(ast.parse(source_text))
        lines = source_text.splitlines(keepends=True)
        lines[assignment.lineno - 1:assignment.end_lineno] = [
            'PINNED_SOURCES = ' + pprint.pformat(tuple(pins.values()), width=110, sort_dicts=False) + '\n']
        updated_builder = ''.join(lines)
        tree = ast.parse(updated_builder)
        capabilities = builder_capabilities(tree)
        snapshot = {'schema': 'GitLabWorkspaceSourceSnapshots/v1', 'sources': records,
                    'workspaceFiles': workspace_files(ROOT),
                    'capabilities': {'group': capabilities, 'repository': capabilities}}
        result = check_snapshot(snapshot, tree, {}, staged)
        for tool, staged_path in staged.items():
            os.replace(staged_path, archive_dir / records[tool]['filename'])
        if updated_builder != source_text:
            builder.atomic_write(builder_path, updated_builder.encode('utf-8'))
        snapshot_bytes = (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
        if not SNAPSHOTS.exists() or SNAPSHOTS.read_bytes() != snapshot_bytes:
            builder.atomic_write(SNAPSHOTS, snapshot_bytes)
        return result


def freeze_workspace() -> dict:
    """Snapshot kit-owned changes while preserving every reviewed upstream pin."""
    builder_path = ROOT / 'scripts/build-workflow-kit.py'
    tree = ast.parse(builder_path.read_text(encoding='utf-8'))
    snapshot = json.loads(SNAPSHOTS.read_text(encoding='utf-8'))
    snapshot['workspaceFiles'] = workspace_files(ROOT)
    capabilities = builder_capabilities(tree)
    snapshot['capabilities'] = {'group': capabilities, 'repository': capabilities}
    result = check_snapshot(snapshot, tree, {}, {})
    builder = load_module('kit_sources_builder', builder_path)
    builder.atomic_write(SNAPSHOTS, (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8'))
    return result


def parse_source_repos(arguments: list[str]) -> dict[str, Path]:
    repos = {}
    for argument in arguments:
        tool, _, path = argument.partition('=')
        if tool in repos or tool not in REPOS or not path:
            raise ValueError(f'Expected a single TOOL=PATH per source: {argument}')
        repo = Path(path).resolve(strict=True)
        if not repo.is_dir():
            raise ValueError(f'{tool}: source path must be a directory')
        repos[tool] = repo
    return repos


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze', action='store_true', help='Snapshot explicitly supplied upstream sources.')
    parser.add_argument('--freeze-workspace', action='store_true', help='Snapshot kit-owned changes without changing upstream sources.')
    parser.add_argument('--tool', action='append', choices=tuple(REPOS), help='Freeze only these reviewed upstreams; preserve all other frozen source records and archives.')
    parser.add_argument('--candidate-source', action='append', default=[], metavar='TOOL=SHA',
                        help='Freeze an exact local commit under a distinct candidate archive name.')
    parser.add_argument('--source-repo', action='append', default=[], metavar='TOOL=PATH',
                        help='Compare or freeze this explicitly selected local checkout.')
    parser.add_argument('--archives-only', action='store_true', help='Verify fixed archives (the default).')
    args = parser.parse_args()
    if args.tool and not args.freeze:
        parser.error('--tool requires --freeze')
    if args.candidate_source and (not args.freeze or args.tool):
        parser.error('--candidate-source requires --freeze and selects its own tools')
    if args.freeze_workspace and args.freeze:
        parser.error('--freeze-workspace cannot be combined with --freeze')
    if args.archives_only and (args.freeze or args.freeze_workspace):
        parser.error('--archives-only cannot be combined with a freeze operation')
    if args.source_repo and (args.archives_only or args.freeze_workspace):
        parser.error('--source-repo cannot be combined with --archives-only or --freeze-workspace')
    candidates = {}
    for source in args.candidate_source:
        tool, _, commit = source.partition('=')
        if tool in candidates or tool not in REPOS or not commit:
            parser.error(f'Expected a single TOOL=SHA per candidate: {source}')
        candidates[tool] = commit
    try:
        source_repos = parse_source_repos(args.source_repo)
        if args.freeze_workspace:
            result = freeze_workspace()
        elif args.freeze:
            result = freeze(args.tool, candidates=candidates, source_repos=source_repos)
        else:
            result = check(source_repos)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        raise SystemExit(1)

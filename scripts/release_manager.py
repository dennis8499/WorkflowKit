"""Pinned, resumable multi-repository releases using only the standard library.

Planning reads local Git and GitHub metadata. Execution prepares independent
clones, fast-forwards main, waits for CI, and verifies published bytes.
GitlabWorkSpace waits for the operator's verified desktop release tag.
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timezone
import functools
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import pprint
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

SCHEMA = 'workspace-release/v1'
SPECS = {
    'WorkflowKit': {'version': 'VERSION', 'workflow': 'release.yml', 'tool': 'workflowkit'},
    'code-base-llm-wiki': {'version': 'VERSION', 'workflow': 'release.yml', 'tool': 'codebase-wiki'},
    'MergeReviewer': {'version': 'skills/merge-reviewer/VERSION', 'workflow': 'ci.yml', 'tool': 'merge-reviewer'},
    'SecurityReviewer': {'version': 'skills/security-reviewer/VERSION', 'workflow': 'ci.yml', 'tool': 'security-reviewer'},
    'ReleaseReviewer': {'version': 'skills/release-reviewer/VERSION', 'workflow': 'ci.yml', 'tool': 'release-reviewer'},
    'GitlabWorkSpace': {'version': 'package.json', 'workflow': 'release.yml'},
}
WORKSPACE_UPSTREAMS = frozenset({'code-base-llm-wiki', 'MergeReviewer', 'ReleaseReviewer', 'SecurityReviewer'})
STABLE = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z')
RUN_ID = re.compile(r'\d{8}T\d{6}Z-[a-f0-9]{8}\Z')


class ReleaseError(RuntimeError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def version_tuple(value):
    if not isinstance(value, str) or not STABLE.fullmatch(value):
        raise ReleaseError(f'Expected stable X.Y.Z version, got {value!r}')
    return tuple(map(int, value.split('.')))


def remote_slug(value):
    match = re.fullmatch(r'(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?', value)
    if not match:
        raise ReleaseError('origin must be a GitHub HTTPS or SSH repository without embedded credentials')
    return match[1]


def git(root, *args, raw=False, timeout=120):
    root = Path(root).resolve()
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never')
    result = subprocess.run(['git', '-c', f'safe.directory={root.as_posix()}',
                             '-c', 'core.hooksPath=' + os.devnull,
                             '-c', 'commit.gpgSign=false', '--no-optional-locks',
                             '-C', str(root), *args], env=env, capture_output=True, timeout=timeout)
    if result.returncode:
        # Git URLs are validated before a network operation; do not print credential-helper output.
        raise ReleaseError(f'Git {args[0]} failed in {root.name}: ' + result.stderr.decode('utf-8', 'replace')[-1800:])
    return result.stdout if raw else result.stdout.decode('utf-8').strip()


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlsplit(req.full_url).netloc != urllib.parse.urlsplit(newurl).netloc:
            redirected.remove_header('Authorization')
        return redirected


class GitHub:
    def __init__(self):
        self.opener = urllib.request.build_opener(SafeRedirect())

    @functools.lru_cache(maxsize=1)
    def token(self):
        supplied = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
        if supplied:
            return supplied
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never')
        result = subprocess.run(['git', 'credential', 'fill'], input='protocol=https\nhost=github.com\n\n',
                                capture_output=True, text=True, env=env, timeout=30)
        fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
        if result.returncode or not fields.get('password'):
            raise ReleaseError('Existing GitHub authentication is unavailable')
        return fields['password']

    def request(self, method, endpoint, body=None, raw=False):
        url = 'https://api.github.com/' + endpoint.lstrip('/')
        headers = {'Authorization': 'Bearer ' + self.token(), 'Accept': 'application/vnd.github+json',
                   'User-Agent': 'workspace-release', 'X-GitHub-Api-Version': '2022-11-28'}
        data = encoded(body) if body is not None else None
        if data is not None:
            headers['Content-Type'] = 'application/json'
        try:
            with self.opener.open(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=60) as response:
                payload = response.read()
            return payload if raw else json.loads(payload) if payload else None
        except urllib.error.HTTPError as error:
            if error.code == 404 and method == 'GET':
                return None
            raise ReleaseError(f'GitHub {method} {endpoint.split("?")[0]} returned HTTP {error.code}') from None

    def pages(self, endpoint, field=None):
        rows = []
        separator = '&' if '?' in endpoint else '?'
        for page in range(1, 1001):
            data = self.request('GET', endpoint + f'{separator}per_page=100&page={page}')
            chunk = data.get(field, []) if field else data or []
            rows.extend(chunk)
            if len(chunk) < 100:
                return rows
        raise ReleaseError('GitHub pagination exceeded 1000 pages')

    def tag_sha(self, slug, tag):
        obj = self.request('GET', f'repos/{slug}/git/ref/tags/{urllib.parse.quote(tag, safe="")}')
        if not obj:
            return None
        obj = obj['object']
        for _ in range(10):
            if obj['type'] == 'commit':
                return obj['sha']
            if obj['type'] != 'tag':
                break
            obj = self.request('GET', f'repos/{slug}/git/tags/{obj["sha"]}')['object']
        raise ReleaseError(f'Invalid tag target in {slug}')

    def latest(self, slug):
        releases = self.pages(f'repos/{slug}/releases')
        stable = [item for item in releases if not item['draft'] and not item['prerelease']
                  and item['tag_name'].startswith('v') and STABLE.fullmatch(item['tag_name'][1:])]
        return max(stable, key=lambda item: version_tuple(item['tag_name'][1:]), default=None)

    def download(self, asset):
        # Use the asset API so the same path also works for private repositories.
        asset_id = asset['id']
        url = asset['url']
        if not url.startswith('https://api.github.com/repos/') or not url.endswith('/releases/assets/' + str(asset_id)):
            raise ReleaseError('Unexpected release asset URL')
        request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + self.token(),
                    'Accept': 'application/octet-stream', 'User-Agent': 'workspace-release'})
        with self.opener.open(request, timeout=60) as response:
            data = response.read()
        if len(data) != asset['size'] or asset.get('digest') != 'sha256:' + digest(data):
            raise ReleaseError(f'Release asset digest or size mismatch: {asset["name"]}')
        return data


def repository_path(workspace, name):
    workspace = Path(workspace)
    flat = workspace / name
    category = 'Extensions' if name == 'GitlabWorkSpace' else 'Skills'
    grouped = workspace / category / name
    return grouped if grouped.exists() or not flat.exists() else flat


def require_workspace_release_target(root, version):
    try:
        manifest, lock, target = (
            json.loads((root / filename).read_text(encoding='utf-8'))
            for filename in ('package.json', 'package-lock.json', 'release-target.json')
        )
        locked = lock['packages']['']
        if (target['schema'] == 'gitlab-workspace/release-target/v1'
                and manifest['name'] == lock['name'] == locked['name'] == 'gitlab-workspace'
                and manifest['version'] == lock['version'] == locked['version'] == target['version'] == version):
            return
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ReleaseError('GitlabWorkSpace candidate must commit matching package, lockfile and release-target versions: ' + version)


def affects_delivery(name, path):
    # The kit ships its root README and the extension ships its public docs.
    # Unknown paths stay relevant even when they have no known packaging rule.
    if name == 'WorkflowKit' and path == 'README.md':
        return True
    if path.startswith(('.github/workflows/', 'tests/', 'test/', 'docs/work/')):
        return False
    if name != 'GitlabWorkSpace' and (path.startswith('docs/') or path in ('README.md', 'CHANGELOG.md', 'ChangeLog.md')):
        return False
    if name == 'code-base-llm-wiki' and path.startswith('wiki/'):
        return False
    if name == 'WorkflowKit' and path.startswith(('validation/', 'scripts/benchmark-')):
        return False
    if path in ('scripts/release_ci.py', 'scripts/test_release_ci.py', 'scripts/verified_tests.py',
                'scripts/release_manager.py', 'scripts/upstream_evidence.py', 'scripts/test.py'):
        return False
    return True


def assess(workspace, name, base=None):
    """Local advice only. Explicit --version always remains an operator decision."""
    root = repository_path(workspace, name)
    if not base:
        tags = git(root, 'tag', '--merged', 'HEAD', '--list', 'v*').splitlines()
        stable = [t for t in tags if STABLE.fullmatch(t[1:])]
        base = max(stable, key=lambda tag: version_tuple(tag[1:]), default=None)
    if not base:
        return {'repository': name, 'decision': 'review', 'reason': 'no stable local baseline'}
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+|[0-9a-f]{40}', base):
        raise ReleaseError('Expected a stable tag or full commit for --base')
    revision = git(root, 'rev-parse', '--verify', base + '^{commit}')
    git(root, 'merge-base', '--is-ancestor', revision, 'HEAD')
    changed = git(root, 'diff', '--no-ext-diff', '--no-renames', '--name-only', '-z', revision, '--', raw=True)
    changed += git(root, 'ls-files', '--others', '--exclude-standard', '-z', raw=True)
    paths = sorted(set(changed.decode('utf-8').split(chr(0))) - {''})
    relevant = [path for path in paths if affects_delivery(name, path)]
    return {'repository': name, 'base': base, 'baseSha': revision, 'changed': len(paths),
            'decision': 'review' if relevant else 'no-release-needed', 'deliveryPaths': relevant}


def consumer(name):
    if name in WORKSPACE_UPSTREAMS:
        return 'WorkflowKit'
    if name == 'WorkflowKit':
        return 'GitlabWorkSpace'
    return None


def release_order(selected):
    groups = [sorted(selected & WORKSPACE_UPSTREAMS)]
    return groups + [[name] for name in ('WorkflowKit', 'GitlabWorkSpace') if name in selected]


def pin_release(api, slug, name, version):
    """Freeze the tag and every official asset, without a sibling checkout."""
    tag = 'v' + version
    sha = api.tag_sha(slug, tag)
    release = api.request('GET', f'repos/{slug}/releases/tags/{tag}')
    if (not sha or not re.fullmatch('[0-9a-f]{40}', sha) or not release
            or release.get('tag_name') != tag or release.get('draft') is not False
            or release.get('prerelease') is not False):
        raise ReleaseError(f'{name} {tag} is not a published stable release')
    assets = release['assets']
    hashes = {a['name']: a.get('digest') for a in assets}
    if (len(hashes) != len(assets) or set(hashes) != expected_assets(name, version)
            or any(not re.fullmatch(r'sha256:[a-f0-9]{64}', value or '') for value in hashes.values())):
        raise ReleaseError('Incomplete official release digests: ' + name)
    return {'slug': slug, 'version': version, 'sha': sha, 'assets': hashes}


def check_workspace_compatibility(descriptor, extension_version):
    # Match the current GitlabWorkSpace workflowKitCompatibility.ts and the
    # profiles used by the installed extension before changing its release pin.
    api = {key: descriptor.get(key) for key in ('workspaceContract', 'installerApi', 'statusApi')}
    if (descriptor.get('package') != 'gitlab-workspace-kit'
            or any(type(value) is not int for value in api.values())
            or api != {'workspaceContract': 2, 'installerApi': 1, 'statusApi': 1}
            or not isinstance(descriptor.get('profiles'), list)
            or not all(profile in descriptor['profiles'] for profile in ('group', 'repository'))
            or version_tuple(descriptor.get('minimumExtensionVersion')) > version_tuple(extension_version)):
        raise ReleaseError('Pinned WorkflowKit is incompatible with the selected GitlabWorkSpace')


def make_plan(workspace, versions, api, *, exclude_workbench=False, use=None):
    workspace = Path(workspace).resolve()
    if exclude_workbench and 'GitlabWorkSpace' in versions:
        raise ReleaseError('Cannot select GitlabWorkSpace with --exclude-workbench')
    use = use or {}
    selected = set(versions)
    unknown = (selected | set(use)) - set(SPECS)
    if unknown:
        raise ReleaseError('Unknown repositories: ' + ', '.join(sorted(unknown)))
    for name, version in use.items():
        version_tuple(version)
        if name in selected or consumer(name) not in selected:
            raise ReleaseError(f'--use {name} requires only its consumer as a release target')
    repos = {}
    for name in sorted(selected):
        spec = SPECS[name]
        root = repository_path(workspace, name)
        if git(root, 'status', '--porcelain', '--untracked-files=all'):
            raise ReleaseError(f'{name} has uncommitted changes; commit the intended release candidate first')
        remote = git(root, 'remote', 'get-url', 'origin')
        slug = remote_slug(remote)
        candidate = git(root, 'rev-parse', 'HEAD')
        main = api.request('GET', f'repos/{slug}/git/ref/heads/main')
        if not main:
            raise ReleaseError(f'{name} has no remote main branch')
        main_sha = main['object']['sha']
        git(root, 'merge-base', '--is-ancestor', main_sha, candidate)
        release = api.latest(slug)
        baseline = api.tag_sha(slug, release['tag_name']) if release else None
        baseline_tree = api.request('GET', f'repos/{slug}/git/commits/{baseline}')['tree']['sha'] if baseline else None
        tree = git(root, 'rev-parse', 'HEAD^{tree}')
        repos[name] = {'name': name, 'remote': remote, 'slug': slug, 'candidate': candidate,
                       'candidateTree': tree, 'remoteMain': main_sha, 'baseline': baseline,
                       'baselineTag': release['tag_name'] if release else None,
                       'changed': tree != baseline_tree, 'workflow': spec['workflow']}
    pins = {}
    for name, version in sorted(use.items()):
        owner = repos[consumer(name)]['slug'].split('/')[0]
        pins[name] = pin_release(api, f'{owner}/{name}', name, version)
    for name, row in repos.items():
        row['selected'] = True
        row['targetVersion'] = versions[name]
        row['dependencies'] = sorted(dep for dep in selected if consumer(dep) == name)
        if not row['changed'] and not row['dependencies'] and not any(consumer(dep) == name for dep in pins):
            raise ReleaseError('Version supplied for unchanged repository: ' + name)
        target = version_tuple(versions[name])
        if name == 'GitlabWorkSpace':
            require_workspace_release_target(repository_path(workspace, name), versions[name])
        if row['baselineTag'] and target <= version_tuple(row['baselineTag'][1:]):
            raise ReleaseError(f'{name} target version must exceed {row["baselineTag"]}')
        if api.request('GET', f'repos/{row["slug"]}/releases/tags/v{versions[name]}') or api.tag_sha(row['slug'], 'v' + versions[name]):
            raise ReleaseError(f'{name} target tag/version already exists')
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8]
    return {'schema': SCHEMA, 'id': run_id, 'createdAt': now(), 'workspace': str(workspace),
            'repositories': repos, 'order': release_order(selected), 'use': pins,
            'workers': 4, 'completion': 'published-assets-verified'}


def safe_entries(data):
    entries = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) > 15000:
            raise ReleaseError('Archive has too many entries')
        seen = set()
        for item in archive.infolist():
            original = item.orig_filename
            path = PurePosixPath(original.rstrip('/'))
            if (not original or '\\' in original or '\x00' in original or path.is_absolute()
                    or any(part in ('..', '.') or ':' in part for part in original.rstrip('/').split('/'))
                    or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1):
                raise ReleaseError('Unsafe ZIP member')
            if item.is_dir():
                continue
            key = path.as_posix().casefold()
            if key in seen or item.file_size > 64 * 1024 * 1024:
                raise ReleaseError('Duplicate or oversized ZIP member')
            seen.add(key)
            total += item.file_size
            if total > 400 * 1024 * 1024:
                raise ReleaseError('Expanded ZIP exceeds size limit')
            entries[path.as_posix()] = archive.read(item)
    return entries


def expected_assets(name, version):
    if name == 'GitlabWorkSpace':
        return {f'gitlab-workspace-{version}.vsix', 'SHA256SUMS'}
    if name == 'WorkflowKit':
        return {f'gitlab-workspace-kit-{version}.zip', f'workflowkit-installer-{version}.py', 'release.json', 'SHA256SUMS'}
    if name == 'code-base-llm-wiki':
        return {'codebase-llm-wiki-codex.zip', 'codebase-llm-wiki-copilot.zip', 'update-manifest.json', 'SHA256SUMS'}
    tool = SPECS[name]['tool']
    base = f'{tool}-{version}.zip'
    return {base, base + '.sha256'} if name in ('ReleaseReviewer', 'SecurityReviewer') else {base}


def verify_checksums(files):
    for name in files:
        if name != 'SHA256SUMS' and not name.endswith('.sha256'):
            continue
        rows = files[name].decode('ascii').splitlines()
        declared = set()
        for line in rows:
            match = re.fullmatch(r'([a-f0-9]{64})  ([^/\\]+)', line)
            if not match or match[2] not in files or match[2] in declared or digest(files[match[2]]) != match[1]:
                raise ReleaseError('Invalid published checksum manifest')
            declared.add(match[2])
        if not declared:
            raise ReleaseError('Empty published checksum manifest')
        if name == 'SHA256SUMS' and declared != set(files) - {'SHA256SUMS'}:
            raise ReleaseError('Incomplete published checksum manifest')


def source_entries(root, name):
    if name == 'code-base-llm-wiki':
        module = load_module(root / 'tools/release.py', '_release_wiki')
        version = module.read_version(root)
        return dict(module.package_entries(root, module.package_files(root, 'codex'), 'codex', version))
    tool = SPECS[name]['tool']
    directory = root / 'skills' / tool
    files = {}
    for relative in git(root, 'ls-files', '--', f'skills/{tool}').splitlines():
        path = root / relative
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ReleaseError('Linked release source')
        files[path.relative_to(directory).as_posix()] = path.read_bytes()
    return files


def unpack_source_archive(name, version, data):
    entries = safe_entries(data)
    if name == 'code-base-llm-wiki':
        prefix = f'codebase-llm-wiki-codex-{version}/'
    else:
        prefix = SPECS[name]['tool'] + '/'
    if prefix and any(not key.startswith(prefix) for key in entries):
        raise ReleaseError('Unexpected archive entry root')
    actual = {key[len(prefix):]: value for key, value in entries.items()}
    return actual


def verify_source_archive(root, name, version, data):
    actual = unpack_source_archive(name, version, data)
    if actual != source_entries(root, name):
        raise ReleaseError(f'{name} official archive differs from committed source')
    return actual


def asset_name(name, version):
    if name == 'code-base-llm-wiki':
        return 'codebase-llm-wiki-codex.zip'
    return SPECS[name]['tool'] + '-' + version + '.zip'


def split_readme_summary(introduction):
    title = re.match(r'# [^\n]*\n(?:[ \t]*\n)*', introduction)
    start = title.end() if title else 0
    paragraph_break = re.search(r'\n[ \t]*\n', introduction[start:])
    end = start + paragraph_break.start() if paragraph_break else len(introduction)
    return introduction[:end], introduction[end:]


def update_workflowkit_readme(text, version):
    version_number = r'\d+\.\d+\.\d+'
    sections = re.split(r'(?m)(?=^## )', text)
    summary, history = split_readme_summary(sections[0])
    summary = re.sub(rf'(?m)^WorkflowKit {version_number}(?=\s|$)', f'WorkflowKit {version}', summary, count=1)
    sections[0] = summary + history
    for index, section in enumerate(sections[1:], 1):
        if not section.startswith('## 安裝\n'):
            continue
        section = re.sub(rf'\bgitlab-workspace-kit-{version_number}\.zip\b', f'gitlab-workspace-kit-{version}.zip', section)
        section = re.sub(
            rf'\[WorkflowKit {version_number} 正式附件\]'
            rf'\((https://github\.com/[^/\s)]+/WorkflowKit/releases/tag/v){version_number}\)',
            rf'[WorkflowKit {version} 正式附件](\g<1>{version})',
            section,
        )
        sections[index] = re.sub(
            rf'(\binstall\.py[ \t]+status[ \t]+[^\n]*?[ \t]+--expected-version[ \t]+){version_number}(?=\s|$)',
            rf'\g<1>{version}',
            section,
        )
    return ''.join(sections)


def bump_version(root, name, version):
    if name == 'GitlabWorkSpace':
        require_workspace_release_target(root, version)
        return
    path = root / SPECS[name]['version']
    previous = path.read_text(encoding='utf-8').strip()
    atomic_write(path, (version + '\n').encode())
    readme = root / 'README.md'
    if readme.is_file():
        text = readme.read_text(encoding='utf-8')
        if name == 'WorkflowKit':
            atomic_write(readme, update_workflowkit_readme(text, version).encode('utf-8'))
            return
        first_section = re.search(r'^## ', text, re.MULTILINE)
        end = first_section.start() if first_section else len(text)
        # Update the current introductory version; preserve dated release history.
        introduction = re.sub(r'(?<![\d.])' + re.escape(previous) + r'(?![\d.])', version, text[:end])
        text = introduction + text[end:]
        sections = re.split(r'(?m)(?=^## )', text)
        for index, section in enumerate(sections):
            if re.match(r'^##\s+v?\d+\.\d+\.\d+\b', section):
                continue
            for tool in ('merge-reviewer', 'release-reviewer', 'security-reviewer', 'gitlab-workspace', 'gitlab-workspace-kit'):
                section = section.replace(f'{tool}-{previous}.zip', f'{tool}-{version}.zip')
                section = section.replace(f'{tool}-{previous}.vsix', f'{tool}-{version}.vsix')
            sections[index] = section.replace(f'scripts/package_release.py --tag v{previous}', f'scripts/package_release.py --tag v{version}')
        atomic_write(readme, ''.join(sections).encode('utf-8'))


def refresh_workspace_readme(root, changes):
    path = root / 'README.md'
    if not path.is_file():
        return
    sections = re.split(r'(?m)(?=^## )', path.read_text(encoding='utf-8'))
    version_file = root / 'VERSION'
    standalone_kit = version_file.is_file()
    current_version = (version_file.read_text(encoding='utf-8').strip() if standalone_kit
                       else json.loads((root / 'package.json').read_text(encoding='utf-8'))['version'])
    for index, section in enumerate(sections):
        heading = re.match(r'^##\s+v?(\d+\.\d+\.\d+)\b', section)
        if heading and heading[1] != current_version:
            continue
        history = ''
        if standalone_kit and index == 0:
            section, history = split_readme_summary(section)
        for alias, previous, version in changes:
            section = section.replace(alias + ' ' + previous, alias + ' ' + version)
        sections[index] = section + history
    atomic_write(path, ''.join(sections).encode('utf-8'))


def rewrite_pins(builder, pins):
    text = builder.read_text(encoding='utf-8')
    tree = ast.parse(text)
    node = next(item for item in tree.body if isinstance(item, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == 'PINNED_SOURCES' for target in item.targets))
    lines = text.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = ['PINNED_SOURCES = ' + pprint.pformat(tuple(pins), width=110, sort_dicts=False) + '\n']
    atomic_write(builder, ''.join(lines).encode('utf-8'))


def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return True
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x1000, False, pid)
        if handle:
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel.CloseHandle(handle)
            return True
        return ctypes.get_last_error() != 87
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class Journal:
    def __init__(self, root, plan=None, run_id=None):
        self.root = Path(root).resolve()
        self.guard = threading.RLock()
        run_id = plan['id'] if plan else run_id
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ReleaseError('Invalid release run ID')
        self.directory = self.root / run_id
        if plan:
            self.directory.mkdir(parents=True, exist_ok=False)
            self.plan = plan
            self.state = {'schema': SCHEMA, 'planSha256': digest(encoded(plan)), 'createdAt': now(),
                          'status': 'planned', 'steps': {}, 'repositories': {}}
            atomic_write(self.directory / 'plan.json', encoded(plan))
            self.save()
        else:
            self.plan = json.loads((self.directory / 'plan.json').read_text(encoding='utf-8'))
            self.state = json.loads((self.directory / 'state.json').read_text(encoding='utf-8'))
            if self.plan.get('schema') != SCHEMA or self.state.get('planSha256') != digest(encoded(self.plan)):
                raise ReleaseError('Release plan changed or has an unsupported schema')

    def save(self):
        with self.guard:
            atomic_write(self.directory / 'state.json', encoded(self.state))

    def repo(self, name, **fields):
        with self.guard:
            row = self.state['repositories'].setdefault(name, {})
            row.update(fields)
            self.save()
            return dict(row)

    def step(self, name, action, reuse=True):
        with self.guard:
            previous = self.state['steps'].get(name)
            if reuse and previous and previous['status'] == 'success':
                return previous['result']
            row = {'status': 'running', 'startedAt': now(), 'attempt': (previous or {}).get('attempt', 0) + 1}
            self.state['steps'][name] = row
            self.save()
        started = time.monotonic()
        try:
            result = action()
        except BaseException as error:
            with self.guard:
                row.update(status='failed', endedAt=now(), seconds=round(time.monotonic() - started, 3),
                           error=type(error).__name__ + ': ' + str(error))
                self.save()
            raise
        with self.guard:
            row.update(status='success', endedAt=now(), seconds=round(time.monotonic() - started, 3), result=result)
            self.save()
        return result

    @contextmanager
    def lock(self, resume=False):
        # Changing the evidence destination must not permit a second release
        # against the same workspace. Keep ownership at its canonical root.
        lock_root = Path(self.plan['workspace']) / '.release-evidence' if 'workspace' in self.plan else self.root
        lock_root.mkdir(parents=True, exist_ok=True)
        path = lock_root / 'release.lock'
        owner = {'runId': self.plan['id'], 'pid': os.getpid(), 'startedAt': now()}
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            old = json.loads(path.read_text(encoding='utf-8'))
            if not resume or old.get('runId') != owner['runId'] or pid_alive(old.get('pid')):
                raise ReleaseError('Another release owns the workspace lock: ' + str(old.get('runId')))
            path.unlink()
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(encoded(owner))
        try:
            yield
        finally:
            if path.exists() and json.loads(path.read_text(encoding='utf-8')) == owner:
                path.unlink()


class Runner:
    def __init__(self, journal, api, poll_seconds=15, timeout=7200):
        self.journal, self.api = journal, api
        self.plan, self.directory = journal.plan, journal.directory
        self.workspace = Path(self.plan['workspace'])
        self.poll_seconds, self.timeout = poll_seconds, timeout
        self.stop_event = threading.Event()

    def check_stop(self):
        if self.stop_event.is_set():
            raise ReleaseError('Release interrupted; resume the retained run')

    def spec(self, name):
        return self.plan['repositories'][name]

    def tree(self, name):
        # Keep checkouts independent of a potentially deeply nested evidence
        # directory; Git and Python must both support these paths on Windows.
        return self.workspace / '.release-worktrees' / self.plan['id'] / name

    def source_in_main(self, slug, sha, main):
        if sha == main:
            return True
        comparison = self.api.request('GET', f'repos/{slug}/compare/{sha}...main')
        return bool(comparison and comparison.get('merge_base_commit', {}).get('sha') == sha)

    def verify_inputs(self):
        repos = self.plan['repositories']
        if 'use' in self.plan:
            # Explicit plans never inspect unrelated working trees. Old journals
            # keep their original frozen selection and dependency convention.
            selected = set(repos)
            pins = self.plan['use']
            if (not selected or selected - set(SPECS) or self.plan['order'] != release_order(selected)
                    or any(not row['selected'] or row['dependencies'] != sorted(
                        dep for dep in selected if consumer(dep) == name) for name, row in repos.items())
                    or any(dep in selected or consumer(dep) not in selected for dep in pins)):
                raise ReleaseError('Invalid explicit release scope; create a new release plan')
            for dep, pin in pins.items():
                owner = repos[consumer(dep)]['slug'].split('/')[0]
                version_tuple(pin['version'])
                if pin_release(self.api, f'{owner}/{dep}', dep, pin['version']) != pin:
                    raise ReleaseError('Pinned release changed: ' + dep)
        elif (set(repos) not in (set(SPECS), set(SPECS) - {'GitlabWorkSpace'})
              or repos.get('GitlabWorkSpace', {}).get('dependencies')
              or set(self.spec('WorkflowKit')['dependencies']) - WORKSPACE_UPSTREAMS):
            raise ReleaseError('Workspace integration changed; create a new release plan')
        for name, row in self.plan['repositories'].items():
            if not row['selected']:
                continue
            prepared = self.journal.state['repositories'].get(name, {}).get('releaseSha')
            pushed = self.journal.state['steps'].get(name + '/push', {}).get('status') == 'success'
            published = self.journal.state['steps'].get(name + '/publish', {}).get('status') == 'success'
            if published or (name == 'GitlabWorkSpace' and pushed):
                main = self.api.request('GET', f'repos/{row["slug"]}/git/ref/heads/main')['object']['sha']
                if not prepared or not self.source_in_main(row['slug'], prepared, main):
                    raise ReleaseError(f'{name} release source is no longer in main')
                continue
            root = repository_path(self.workspace, name)
            if (git(root, 'rev-parse', 'HEAD') != row['candidate']
                    or git(root, 'status', '--porcelain', '--untracked-files=all')
                    or git(root, 'remote', 'get-url', 'origin') != row['remote']):
                raise ReleaseError(f'{name} candidate changed; create a new plan')
            if name == 'GitlabWorkSpace':
                require_workspace_release_target(root, row['targetVersion'])
            main = self.api.request('GET', f'repos/{row["slug"]}/git/ref/heads/main')['object']['sha']
            if main not in {row['remoteMain'], prepared}:
                raise ReleaseError(f'{name} main advanced; create a new plan')

    def command(self, name, label, command):
        self.check_stop()
        directory = self.directory / 'logs' / name
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (label + '-' + uuid.uuid4().hex[:8] + '.log')
        env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never')
        env.pop('ELECTRON_RUN_AS_NODE', None)
        with path.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(command, ensure_ascii=False) + '\n')
            stream.flush()
            result = subprocess.run(command, cwd=self.tree(name), env=env, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=self.timeout)
        if result.returncode:
            raise ReleaseError(f'{name} {label} failed with exit {result.returncode}; log: {path}')
        return {'exitCode': 0, 'log': str(path)}

    def checkout(self, name, *, revision=None):
        target = self.tree(name)
        row = self.spec(name)
        if revision is not None and not re.fullmatch(r'[0-9a-f]{40}', revision):
            raise ReleaseError('An exact committed revision is required for ' + name)
        revision = revision or row['candidate']
        if target.exists():
            if git(target, 'rev-parse', 'HEAD') != revision or git(target, 'status', '--porcelain'):
                raise ReleaseError(f'Incomplete checkout at {target}; inspect retained evidence before retry')
            return {'path': str(target)}
        target.parent.mkdir(parents=True, exist_ok=True)
        source = repository_path(self.workspace, name)
        cloned = subprocess.run(['git', '-c', f'safe.directory={source.resolve().as_posix()}',
                                 '-c', f'safe.directory={(source.resolve() / ".git").as_posix()}',
                                 '-c', 'core.longpaths=true', '-c', 'core.hooksPath=' + os.devnull,
                                 'clone', '--quiet', '--no-hardlinks', '--no-checkout', '--', str(source), str(target)],
                                capture_output=True, timeout=120)
        if cloned.returncode:
            raise ReleaseError('Isolated clone failed: ' + cloned.stderr.decode('utf-8', 'replace')[-1800:])
        git(target, 'config', 'core.longpaths', 'true')
        git(target, 'config', 'core.autocrlf', 'false')
        git(target, 'remote', 'set-url', 'origin', row['remote'])
        git(target, 'checkout', '--quiet', '--detach', revision)
        for key in ('user.name', 'user.email'):
            try:
                value = git(source, 'config', '--get', key)
            except ReleaseError:
                raise ReleaseError(f'Configure {key} before preparing release commits') from None
            git(target, 'config', key, value)
        return {'path': str(target)}

    def downloads(self, name, version, sha, destination):
        pin = self.plan.get('use', {}).get(name)
        slug = pin['slug'] if pin else self.spec(name)['slug']
        release = self.api.request('GET', f'repos/{slug}/releases/tags/v{version}')
        if not release or release['draft'] or release['prerelease'] or self.api.tag_sha(slug, 'v' + version) != sha:
            raise ReleaseError(f'{name} release/tag is missing or differs from pinned source')
        assets = release['assets']
        if len(assets) != len(expected_assets(name, version)) or {item['name'] for item in assets} != expected_assets(name, version):
            raise ReleaseError(f'{name} published attachment list differs')
        files, records = {}, []
        for asset in assets:
            data = self.api.download(asset)
            if pin and 'sha256:' + digest(data) != pin['assets'][asset['name']]:
                raise ReleaseError('Downloaded release differs from frozen plan: ' + name)
            files[asset['name']] = data
            path = Path(destination) / asset['name']
            if path.exists() and path.read_bytes() != data:
                raise ReleaseError('Previously downloaded attachment changed: ' + asset['name'])
            atomic_write(path, data)
            records.append({'name': asset['name'], 'bytes': len(data), 'sha256': digest(data)})
        verify_checksums(files)
        return files, {'url': release['html_url'], 'sourceSha': sha, 'assets': records}

    def pinned_files(self, name):
        pin = self.plan['use'][name]
        files, record = self.downloads(name, pin['version'], pin['sha'], self.directory / 'downloads' / name)
        atomic_write(self.directory / 'verification' / (name + '-reused.json'), encoded(record))
        return files

    def sync_workflowkit(self):
        root = self.tree('WorkflowKit')
        snapshot_path = root / 'resources/offline-tools/source-snapshots.json'
        snapshot = json.loads(snapshot_path.read_text(encoding='utf-8'))
        builder = root / 'scripts/build-workflow-kit.py'
        tree = ast.parse(builder.read_text(encoding='utf-8'))
        pins = next(ast.literal_eval(item.value) for item in tree.body if isinstance(item, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == 'PINNED_SOURCES' for target in item.targets))
        pins = [dict(item) for item in pins]
        readme_changes = []
        for name in sorted(WORKSPACE_UPSTREAMS):
            row = self.plan['repositories'].get(name)
            frozen = self.plan.get('use', {}).get(name)
            tool = SPECS[name]['tool']
            prior = snapshot['sources'][tool]
            candidate = prior['commit'] if prior['sourceKind'] == 'local-candidate' else None
            if frozen:
                sha, version = frozen['sha'], frozen['version']
                if candidate and candidate != sha:
                    comparison = self.api.request('GET', f"repos/{frozen['slug']}/compare/{candidate}...{sha}")
                    if not comparison or comparison.get('merge_base_commit', {}).get('sha') != candidate:
                        raise ReleaseError('Formal source does not contain the pinned candidate: ' + name)
                data = self.pinned_files(name)[asset_name(name, version)]
            elif not row or not row['selected']:
                if prior['sourceKind'] == 'official-release':
                    continue
                if not row:
                    raise ReleaseError('Local source requires explicit --use or --version: ' + name)
            if row and row['selected']:
                sha = self.journal.state['repositories'][name]['releaseSha']
                version = row['targetVersion']
                source = self.tree(name)
                data = (self.directory / 'downloads' / name / asset_name(name, version)).read_bytes()
            elif not frozen:
                # A previous run may have published an upstream before another
                # dependency failed. Promote its exact formal bytes in the new
                # plan without republishing or retaining local-snapshot pins.
                version = row['baselineTag'][1:] if row['baselineTag'] else None
                if candidate and (not version or version_tuple(version) < version_tuple(prior['version'])):
                    raise ReleaseError('Candidate has no corresponding formal release: ' + name)
                if not candidate and version != prior['version']:
                    raise ReleaseError('Local source snapshot has no matching formal release: ' + name)
                sha, source = row['baseline'], repository_path(self.workspace, name)
                if (git(source, 'rev-parse', 'HEAD') != row['candidate']
                        or git(source, 'status', '--porcelain', '--untracked-files=all')):
                    raise ReleaseError('Unchanged upstream source changed: ' + name)
                # Verify canonical committed bytes, independent of the user's
                # checkout line-ending settings (the isolated clone uses LF).
                if candidate:
                    self.checkout(name, revision=sha)
                else:
                    self.checkout(name)
                source = self.tree(name)
                if candidate:
                    self.require_candidate_ancestor(source, name, candidate, sha)
                files, record = self.downloads(name, version, sha, self.directory / 'downloads' / name)
                data = files[asset_name(name, version)]
                atomic_write(self.directory / 'verification' / (name + '-reused.json'), encoded(record))
            if frozen:
                entries = unpack_source_archive(name, version, data)
                if entries.get('VERSION', b'').strip() != version.encode():
                    raise ReleaseError('Pinned release VERSION mismatch: ' + name)
            else:
                if row['selected'] and candidate:
                    self.require_candidate_ancestor(source, name, candidate, sha)
                entries = verify_source_archive(source, name, version, data)
            pin = next(item for item in pins if item['id'] == tool)
            readme_changes.append(('Wiki' if name == 'code-base-llm-wiki' else name, pin['version'], version))
            filename = ('codebase-llm-wiki-codex-' if name == 'code-base-llm-wiki' else tool + '-') + version + '.zip'
            pin.update(version=version, asset=asset_name(name, version), filename=filename, sha256=digest(data))
            prefix = f'codebase-llm-wiki-codex-{version}' if name == 'code-base-llm-wiki' else tool
            if 'root' in pin:
                pin['root'] = prefix
            atomic_write(root / 'resources/offline-tools/sources' / filename, data)
            hashes = {key: digest(value) for key, value in sorted(entries.items())}
            if name == 'ReleaseReviewer':
                rows = [[key, value] for key, value in sorted(hashes.items(), key=lambda item: item[0].encode('utf-8'))]
                pin['payload_sha256'] = digest(json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
            snapshot['sources'][tool] = {'repository': name, 'version': version, 'filename': filename,
                'entryRoot': prefix, 'sourceKind': 'official-release', 'commit': sha, 'dirty': False,
                'archiveSha256': digest(data), 'treeSha256': digest(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()), 'files': hashes}
            if name == 'ReleaseReviewer':
                snapshot['sources'][tool]['payloadSha256'] = pin['payload_sha256']
        rewrite_pins(builder, pins)
        # Refresh owned overlay/profile fingerprints without consulting dirty sibling checkouts.
        sources = load_module(Path(__file__).with_name('workflow-kit-sources.py'), '_release_workflowkit_sources')
        snapshot['workspaceFiles'] = sources.workspace_files(root)
        atomic_write(snapshot_path, encoded(snapshot))
        refresh_workspace_readme(root, readme_changes)
        self.command('WorkflowKit', 'check-pinned-sources', [sys.executable, '-X', 'utf8', '-B', 'scripts/workflow-kit-sources.py', '--archives-only'])
        # The delivery record also covers releases that were verified in a previous run.
        return {name: snapshot['sources'][SPECS[name]['tool']]['commit'] for name in sorted(WORKSPACE_UPSTREAMS)}

    def sync_workspace_workflowkit_target(self):
        kit = self.plan['repositories'].get('WorkflowKit')
        frozen = self.plan.get('use', {}).get('WorkflowKit')
        if frozen:
            files = self.pinned_files('WorkflowKit')
            published = json.loads(files['release.json'])
            check_workspace_compatibility(published, self.spec('GitlabWorkSpace')['targetVersion'])
            for key, filename in (('package', f"gitlab-workspace-kit-{frozen['version']}.zip"),
                                  ('installer', f"workflowkit-installer-{frozen['version']}.py")):
                asset = published.get('assets', {}).get(key, {})
                if (asset.get('name') != filename or asset.get('sha256') != digest(files[filename])
                        or asset.get('size') != len(files[filename])):
                    raise ReleaseError('WorkflowKit descriptor differs from official ' + key)
        elif not kit or not kit['selected']:
            return
        kit_version = frozen['version'] if frozen else kit['targetVersion']
        descriptor_path = self.directory / 'downloads' / 'WorkflowKit' / 'release.json'
        verification_path = self.directory / 'verification' / ('WorkflowKit-reused.json' if frozen else 'WorkflowKit.json')
        try:
            descriptor_bytes = descriptor_path.read_bytes()
            descriptor = json.loads(descriptor_bytes.decode('utf-8'))
            verification = json.loads(verification_path.read_text(encoding='utf-8'))
            release_sha = frozen['sha'] if frozen else self.journal.state['repositories']['WorkflowKit']['releaseSha']
        except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
            raise ReleaseError('Verified WorkflowKit release descriptor is unavailable') from error
        assets = verification.get('assets')
        record = None
        if isinstance(assets, list):
            record = next((item for item in assets
                           if isinstance(item, dict) and item.get('name') == 'release.json'), None)
        if (descriptor.get('schema') != 'workflowkit-release/v1'
                or descriptor.get('version') != kit_version
                or verification.get('sourceSha') != release_sha
                or not record or record.get('bytes') != len(descriptor_bytes)
                or record.get('sha256') != digest(descriptor_bytes)):
            raise ReleaseError('Verified WorkflowKit release descriptor differs from the planned release')

        target_path = self.tree('GitlabWorkSpace') / 'release-target.json'
        workspace = self.tree('GitlabWorkSpace')
        try:
            target = json.loads(target_path.read_text(encoding='utf-8'))
            workflow_kit = target['workflowKit']
            baseline_target = json.loads(git(workspace, 'show',
                self.spec('GitlabWorkSpace')['candidate'] + ':release-target.json'))
            previous_version = baseline_target['workflowKit']['version']
            if (target.get('schema') != 'gitlab-workspace/release-target/v1'
                    or not isinstance(workflow_kit, dict) or not isinstance(previous_version, str)):
                raise ValueError('invalid release target')
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ReleaseError('GitlabWorkSpace release target has no valid WorkflowKit pin') from error
        workflow_kit['version'] = kit_version
        workflow_kit['descriptorSha256'] = digest(descriptor_bytes)
        atomic_write(target_path, encoded(target))
        current_release = self.spec('GitlabWorkSpace')['targetVersion']
        documentation = [workspace / 'README.md', workspace / 'CONTRIBUTING.md',
                         workspace / 'docs/user-guide.md',
                         workspace / 'docs/releases' / ('v' + current_release + '.md')]
        for path in documentation:
            if path.is_file():
                text = path.read_text(encoding='utf-8')
                updated = text.replace(previous_version, kit_version)
                if updated != text:
                    atomic_write(path, updated.encode('utf-8'))

    @staticmethod
    def require_candidate_ancestor(source, name, candidate, formal_sha):
        if not re.fullmatch(r'[0-9a-f]{40}', candidate) or not re.fullmatch(r'[0-9a-f]{40}', formal_sha):
            raise ReleaseError('Invalid candidate or formal source identity: ' + name)
        try:
            git(source, 'merge-base', '--is-ancestor', candidate, formal_sha)
        except ReleaseError as error:
            raise ReleaseError('Formal source does not contain the pinned candidate: ' + name) from error


    def prepare(self, name):
        row, root = self.spec(name), self.tree(name)
        expected_parent = row['candidate']
        # A crash after commit but before journalling is recovered only for the exact generated commit.
        if git(root, 'rev-parse', 'HEAD') != expected_parent:
            if (git(root, 'log', '-1', '--format=%s') != f'chore(release): prepare {name} v{row["targetVersion"]} [{self.plan["id"]}]'
                    or git(root, 'rev-parse', 'HEAD^') != expected_parent or git(root, 'status', '--porcelain')):
                raise ReleaseError('Prepared checkout changed unexpectedly: ' + name)
            sha = git(root, 'rev-parse', 'HEAD')
            self.journal.repo(name, releaseSha=sha)
            return {'sha': sha}
        if name == 'code-base-llm-wiki':
            previous = git(root, 'show', expected_parent + ':VERSION').strip()
            if version_tuple(previous) > version_tuple(row['targetVersion']):
                raise ReleaseError('Wiki target version cannot downgrade the candidate')
        bump_version(root, name, row['targetVersion'])
        if name == 'code-base-llm-wiki':
            if previous == row['targetVersion']:
                if git(root, 'status', '--porcelain', '--untracked-files=all'):
                    raise ReleaseError('Already-versioned Wiki candidate changed during preparation')
                checked = self.command(name, 'validate-existing-wiki', [sys.executable, '-X', 'utf8', '-B',
                    'tools/validate_release.py', '--tag', 'v' + row['targetVersion'], '--format', 'json'])
                report = json.loads(Path(checked['log']).read_text(encoding='utf-8').split('\n', 1)[1])
                if report.get('ok') is not True:
                    raise ReleaseError('Already-versioned Wiki must pass complete readiness before release')
            else:
                checked = self.command(name, 'refresh-release-metadata', [sys.executable, '-X', 'utf8', '-B',
                    'tools/prepare_release.py', '--baseline', row['candidate'], '--version', row['targetVersion'], '--format', 'json'])
                report = json.loads(Path(checked['log']).read_text(encoding='utf-8').split('\n', 1)[1])
                if (report.get('wiki_ready') is not True or report.get('baseline') != row['candidate']
                        or report.get('version') != row['targetVersion']
                        or not re.fullmatch('sha256:[0-9a-f]{64}', report.get('snapshot_id') or '')):
                    raise ReleaseError('Wiki preparation did not verify the candidate snapshot')
        dependencies = {}
        if name == 'WorkflowKit':
            dependencies = self.sync_workflowkit()
            self.command(name, 'assemble-kit', [sys.executable, '-X', 'utf8', '-B', 'scripts/build-workflow-kit.py', '--sync-installer'])
        elif name == 'GitlabWorkSpace':
            self.sync_workspace_workflowkit_target()
        notes = {'schema': SCHEMA, 'runId': self.plan['id'], 'repository': name, 'targetVersion': row['targetVersion'],
                 'candidate': row['candidate'], 'previousTag': row['baselineTag'],
                 'dependencies': dependencies}
        # Wiki source coverage is intentionally exhaustive. Generated delivery
        # notes belong in external evidence, not an unanalysed new source path.
        notes_path = (self.directory / 'notes' / (name + '.json') if name == 'code-base-llm-wiki'
                      else root / 'docs/releases' / ('v' + row['targetVersion'] + '.json'))
        atomic_write(notes_path, encoded(notes))
        git(root, 'diff', '--check')
        git(root, 'add', '--all')
        if git(root, 'diff', '--cached', '--name-only'):
            git(root, 'commit', '-m', f'chore(release): prepare {name} v{row["targetVersion"]} [{self.plan["id"]}]')
        sha = git(root, 'rev-parse', 'HEAD')
        self.journal.repo(name, releaseSha=sha)
        return {'sha': sha}

    def push(self, name):
        self.check_stop()
        row = self.spec(name)
        sha = self.journal.state['repositories'][name]['releaseSha']
        main = self.api.request('GET', f'repos/{row["slug"]}/git/ref/heads/main')['object']['sha']
        if main == sha:
            return {'sha': sha, 'alreadyPushed': True}
        if main != row['remoteMain']:
            raise ReleaseError(f'{name} main changed before push')
        self.check_stop()
        git(self.tree(name), 'push', 'origin', f'{sha}:refs/heads/main', timeout=180)
        return {'sha': sha}

    def ci_contract(self, name):
        row = self.spec(name)
        result = self.command(name, 'describe-release-ci', [sys.executable, '-X', 'utf8', '-B',
                              'scripts/release_ci.py', 'describe', '--repository', row['slug']])
        try:
            contract = json.loads(Path(result['log']).read_text(encoding='utf-8').split('\n', 1)[1])
            cells = contract['cells']
            if (contract['workflow'] == row['workflow'] and isinstance(cells, dict)
                    and contract['canonical'] in cells
                    and all(re.fullmatch(r'[a-z0-9][a-z0-9.-]*', cell) for cell in cells)):
                return {'cells': sorted(cells)}
        except (KeyError, ValueError, IndexError, TypeError):
            pass
        raise ReleaseError(f'{name} has an invalid CI contract: {result["log"]}')

    def wait_ci(self, name, tag=False, resume=False, *, cells=()):
        row = self.spec(name)
        sha = self.journal.state['repositories'][name]['releaseSha']
        expected_ref = 'v' + row['targetVersion'] if tag else 'main'
        deadline = time.monotonic() + self.timeout
        rerun = {}
        endpoint = f'repos/{row["slug"]}/actions/workflows/{row["workflow"]}/runs?head_sha={sha}&event=push'
        while time.monotonic() < deadline:
            self.check_stop()
            runs = self.api.pages(endpoint, 'workflow_runs')
            matching = [run for run in runs if run['head_sha'] == sha and run['head_branch'] == expected_ref
                        and run['event'] == 'push' and run.get('head_repository', {}).get('full_name') == row['slug']]
            if matching:
                run = max(matching, key=lambda item: item['id'])
                self.journal.repo(name, **({'tagRun': run['id']} if tag else {'mainRun': run['id']}))
                if run['status'] == 'completed':
                    if run['conclusion'] == 'success':
                        # A failed-jobs rerun omits previously successful jobs from the
                        # latest attempt. Merge only attempts of this one immutable run.
                        newest = {}
                        attempt_jobs = []
                        for attempt in range(1, run['run_attempt'] + 1):
                            attempt_names = set()
                            for job in self.api.pages(f'repos/{row["slug"]}/actions/runs/{run["id"]}/attempts/{attempt}/jobs', 'jobs'):
                                if job['name'].startswith('Validate [') and job['name'] in attempt_names:
                                    raise ReleaseError('Duplicate validation job in the same CI attempt')
                                attempt_names.add(job['name'])
                                newest[job['name']] = job
                                attempt_jobs.append({'name': job['name'], 'attempt': attempt,
                                    'conclusion': job['conclusion'], 'startedAt': job['started_at'],
                                    'completedAt': job['completed_at']})
                        jobs = list(newest.values())
                        if any(job['conclusion'] not in ('success', 'skipped') for job in jobs):
                            raise ReleaseError('CI success has an unsuccessful job')
                        if not tag:
                            expected = {'Validate [' + cell + ']' for cell in cells}
                            actual = {job['name'] for job in jobs if job['name'].startswith('Validate [')}
                            if not expected or actual != expected or any(newest[key]['conclusion'] != 'success' for key in expected):
                                raise ReleaseError('Required CI matrix is missing, duplicated, or skipped')
                        return {'runId': run['id'], 'attempt': run['run_attempt'], 'url': run['html_url'],
                                'attemptJobs': attempt_jobs,
                                'jobs': [{'name': job['name'], 'conclusion': job['conclusion'], 'startedAt': job['started_at'],
                                          'completedAt': job['completed_at']} for job in jobs]}
                    if resume and run['conclusion'] == 'failure' and run['id'] not in rerun:
                        self.check_stop()
                        self.api.request('POST', f'repos/{row["slug"]}/actions/runs/{run["id"]}/rerun-failed-jobs')
                        rerun[run['id']] = run['run_attempt']
                    elif run['id'] not in rerun or run['run_attempt'] > rerun[run['id']]:
                        raise ReleaseError(f'{name} {expected_ref} CI {run["conclusion"]}: {run["html_url"]}')
            self.stop_event.wait(self.poll_seconds)
        raise ReleaseError(f'Timed out waiting for {name} {expected_ref} CI; resume this run')

    def tag(self, name):
        self.check_stop()
        row = self.spec(name)
        sha = self.journal.state['repositories'][name]['releaseSha']
        main = self.api.request('GET', f'repos/{row["slug"]}/git/ref/heads/main')['object']['sha']
        if name == 'GitlabWorkSpace':
            if not self.source_in_main(row['slug'], sha, main):
                raise ReleaseError('GitlabWorkSpace release source is no longer in main')
        elif main != sha:
            raise ReleaseError(f'{name} main changed before tagging')
        existing = self.api.tag_sha(row['slug'], 'v' + row['targetVersion'])
        if existing and existing != sha:
            raise ReleaseError(f'{name} tag conflicts with pinned release commit')
        if name == 'GitlabWorkSpace' and not existing:
            return None
        if not existing:
            self.check_stop()
            self.api.request('POST', f'repos/{row["slug"]}/git/refs', {'ref': 'refs/tags/v' + row['targetVersion'], 'sha': sha})
        return {'tag': 'v' + row['targetVersion'], 'sha': sha}

    def verify(self, name):
        row = self.spec(name)
        sha = self.journal.state['repositories'][name]['releaseSha']
        files, record = self.downloads(name, row['targetVersion'], sha, self.directory / 'downloads' / name)
        if name == 'WorkflowKit':
            record.update(self.verify_workflowkit(files))
        elif name == 'GitlabWorkSpace':
            entries = safe_entries(files[f'gitlab-workspace-{row["targetVersion"]}.vsix'])
            if any(name.startswith('extension/resources/offline-tools/') for name in entries) or 'extension/out/src/workspace/workflowKitReleases.js' not in entries:
                raise ReleaseError('Extension must contain its online bridge and no bundled package')
        else:
            entries = verify_source_archive(self.tree(name), name, row['targetVersion'], files[asset_name(name, row['targetVersion'])])
            record['sourceFiles'] = len(entries)
            if name == 'code-base-llm-wiki':
                module = load_module(self.tree(name) / 'tools/release.py', '_release_wiki_copilot')
                expected = dict(module.package_entries(self.tree(name), module.package_files(self.tree(name), 'copilot'), 'copilot', row['targetVersion']))
                prefix = f'codebase-llm-wiki-copilot-{row["targetVersion"]}/'
                actual = safe_entries(files['codebase-llm-wiki-copilot.zip'])
                if {key[len(prefix):]: value for key, value in actual.items() if key.startswith(prefix)} != expected or any(not key.startswith(prefix) for key in actual):
                    raise ReleaseError('Wiki Copilot package differs from committed source')
        atomic_write(self.directory / 'verification' / (name + '.json'), encoded(record))
        return record

    def verify_workflowkit(self, files):
        version = self.spec('WorkflowKit')['targetVersion']
        tree = self.tree('WorkflowKit')
        installer_name = f'workflowkit-installer-{version}.py'
        package_name = f'gitlab-workspace-kit-{version}.zip'
        installer = files[installer_name]
        if installer != (tree / 'resources/workflow-kit-installer.py').read_bytes():
            raise ReleaseError('Published installer differs from committed WorkflowKit source')
        profiles = ['group', 'repository']
        receipts = []
        with tempfile.TemporaryDirectory(prefix='workflowkit-delivery-') as temporary:
            stage = Path(temporary)
            dist = stage / 'dist'
            dist.mkdir()
            (stage / 'VERSION').write_text(version, encoding='utf-8')
            for name, data in files.items():
                atomic_write(dist / name, data)
            verifier = load_module(tree / 'scripts/verify-release.py', '_published_workflowkit_verifier')
            verifier.verify(stage)
            with zipfile.ZipFile(dist / package_name) as archive:
                manifest = json.loads(archive.read('workflow-kit/manifest.json'))
            module = load_module(dist / installer_name, '_published_workflowkit_installer')
            installed_wiki_version = manifest['wikiInstalledVersionSha256']
            if installed_wiki_version != module.WIKI_INSTALLED_VERSION_SHA256:
                raise ReleaseError('Manifest and official installer disagree on installed Wiki VERSION')
            package_sha = digest(files[package_name])
            wiki_version_path = '.agents/skills/codebase-wiki/VERSION'
            env = dict(os.environ, HTTP_PROXY='http://127.0.0.1:9', HTTPS_PROXY='http://127.0.0.1:9',
                       ALL_PROXY='http://127.0.0.1:9', NO_PROXY='')
            for profile in profiles:
                target = stage / profile
                target.mkdir()
                if profile == 'repository':
                    subprocess.run(['git', 'init', '-q', str(target)], check=True, capture_output=True)
                command = [sys.executable, '-X', 'utf8', '-B', str(dist / installer_name), '--target', str(target),
                           '--archive', str(dist / package_name), '--profile', profile]
                result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', env=env, timeout=180)
                if result.returncode:
                    raise ReleaseError(f'Published standalone {profile} install failed: {result.stderr[-1200:]}')
                receipt = json.loads(result.stdout)
                installed = json.loads((target / module.MARKER).read_text(encoding='utf-8'))
                if (not isinstance(receipt, dict) or not isinstance(installed, dict)
                        or (receipt.get('version'), receipt.get('profile')) != (version, profile)
                        or (installed.get('version'), installed.get('profile'), installed.get('archiveSha256'))
                           != (version, profile, package_sha)):
                    raise ReleaseError('Installed receipt identity differs from the published archive')
                expected = (installed_wiki_version if profile == 'group'
                            else manifest['profiles'][profile]['files'][wiki_version_path])
                if digest((target / wiki_version_path).read_bytes()) != expected:
                    raise ReleaseError(f'Installed {profile} Wiki VERSION differs from the verified profile')
                module.verify_installed(target, installed)
                receipts.append({'profile': profile, 'version': version,
                                 'installedStateFilesVerified': len(installed['files']), 'nativeStateVerified': True})
        return {'profiles': profiles, 'standalone': True, 'offlineInstalls': receipts,
                'installedWikiVersionContractVerified': True}

    def release_repo(self, name, resume):
        self.check_stop()
        journal = self.journal
        journal.step(name + '/checkout', lambda: self.checkout(name))
        journal.step(name + '/prepare', lambda: self.prepare(name))
        # Detect external changes to a completed prepared clone on every resume.
        root = self.tree(name)
        sha = journal.state['repositories'][name]['releaseSha']
        if git(root, 'rev-parse', 'HEAD') != sha or git(root, 'status', '--porcelain'):
            raise ReleaseError(name + ' prepared source changed')
        if name == 'code-base-llm-wiki' and (root / 'tools/release.py').is_file():
            # The new UAT gate uses the candidate commit when the tag does not exist.
            # Never publish a main update solely to find out the evidence is missing.
            journal.step(name + '/readiness', lambda: self.command(name, 'check-wiki-tag', [
                sys.executable, '-X', 'utf8', '-B', 'tools/release.py', 'validate',
                '--tag', 'v' + self.spec(name)['targetVersion'], '--format', 'json']))
        contract = journal.step(name + '/ci-contract', lambda: self.ci_contract(name))
        journal.step(name + '/push', lambda: self.push(name))
        ci = journal.step(name + '/ci', lambda: self.wait_ci(name, resume=resume, cells=contract['cells']))
        if name == 'GitlabWorkSpace':
            tag = self.tag(name)
            if tag is None:
                journal.repo(name, awaitingDesktop={'sha': sha, 'ciRunId': ci['runId'], 'url': ci['url'],
                             'version': self.spec(name)['targetVersion']})
                return False
            journal.repo(name, awaitingDesktop=None)
            journal.step(name + '/tag', lambda: tag, reuse=False)
        else:
            journal.step(name + '/tag', lambda: self.tag(name))
        journal.step(name + '/publish', lambda: self.wait_ci(name, tag=True, resume=resume))
        # Always re-read the external state; a stale local success is not proof of delivery.
        journal.step(name + '/verify', lambda: self.verify(name), reuse=False)
        return True

    def report(self):
        state = self.journal.state
        started = datetime.fromisoformat(state.get('startedAt', state['createdAt']))
        state['elapsedSeconds'] = round((datetime.now(timezone.utc) - started).total_seconds(), 3)
        state['runnerSeconds'] = sum(max(0, (datetime.fromisoformat(job['completedAt']) - datetime.fromisoformat(job['startedAt'])).total_seconds())
            for key, step in state['steps'].items() if key.endswith(('/ci', '/publish')) and step['status'] == 'success'
            for job in step['result'].get('attemptJobs', step['result'].get('jobs', [])) if job['startedAt'] and job['completedAt'])
        self.journal.save()
        lines = [f'# Release {self.plan["id"]}', '', f'Status: {state["status"]}',
                 f'Elapsed seconds: {state["elapsedSeconds"]}', f'CI runner seconds: {state["runnerSeconds"]}', '',
                 '| Repository | Version | Result |', '| --- | --- | --- |']
        for name, row in self.plan['repositories'].items():
            if row['selected']:
                verification = state['steps'].get(name + '/verify', {})
                result = verification.get('result', {})
                status = 'awaiting desktop verification and manual tag' if state['repositories'].get(name, {}).get('awaitingDesktop') else 'pending'
                lines.append(f'| {name} | {row["targetVersion"]} | {result.get("url", verification.get("status", status))} |')
        if self.plan.get('use'):
            lines += ['', '## Existing releases consumed without publishing', '']
            for name, pin in self.plan['use'].items():
                lines.append(f"- {name} v{pin['version']} @ {pin['sha']}")
        lines += ['', '## Steps', '', '| Step | Status | Seconds |', '| --- | --- | --- |']
        for name, row in state['steps'].items():
            lines.append(f'| {name} | {row["status"]} | {row.get("seconds", "")} |')
        lines += ['', '## Verified attachments', '', '| Repository / attachment | Bytes | SHA-256 |', '| --- | --- | --- |']
        for name in self.plan['repositories']:
            verification = state['steps'].get(name + '/verify', {})
            if verification.get('status') == 'success':
                for asset in verification['result'].get('assets', []):
                    lines.append(f'| {name} / {asset["name"]} | {asset["bytes"]} | `{asset["sha256"]}` |')
        atomic_write(self.directory / 'report.md', ('\n'.join(lines) + '\n').encode('utf-8'))

    def run(self, resume=False):
        self.stop_event.clear()
        with self.journal.lock(resume=resume):
            self.verify_inputs()
            self.journal.state.setdefault('startedAt', now())
            self.journal.state['status'] = 'running'
            self.journal.save()
            try:
                waiting_for_desktop = False
                for group in self.plan['order']:
                    if not group:
                        continue
                    failures = []
                    executor = ThreadPoolExecutor(max_workers=self.plan['workers'])
                    tasks = {}
                    try:
                        tasks = {executor.submit(self.release_repo, name, resume): name for name in group}
                        for future in as_completed(tasks):
                            try:
                                if future.result() is False:
                                    waiting_for_desktop = True
                            except Exception as error:
                                failures.append(tasks[future] + ': ' + str(error))
                    except BaseException:
                        # Signal workers before shutdown waits for them. In-flight
                        # HTTP calls may finish, but no subsequent mutation starts.
                        self.stop_event.set()
                        for future in tasks:
                            future.cancel()
                        raise
                    finally:
                        executor.shutdown(wait=True, cancel_futures=True)
                    if failures:
                        raise ReleaseError('\n'.join(failures))
                    if waiting_for_desktop:
                        break
                self.journal.state['status'] = 'awaiting-desktop-verification' if waiting_for_desktop else 'complete'
            except BaseException:
                self.journal.state['status'] = 'partial' if any(key.endswith('/verify') and row['status'] == 'success'
                    for key, row in self.journal.state['steps'].items()) else 'failed'
                raise
            finally:
                self.report()
        return self.journal.state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--evidence-root', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    assess_parser = sub.add_parser('assess', help='Check local delivery impact without planning or remote access')
    assess_parser.add_argument('repository', choices=sorted(SPECS))
    assess_parser.add_argument('--base', help='Local stable tag or full ancestor SHA (default: highest merged stable tag)')
    plan_parser = sub.add_parser('plan', help='Read candidates and save a frozen release plan; never push or publish')
    plan_parser.add_argument('--version', action='append', default=[], metavar='Repo=X.Y.Z')
    plan_parser.add_argument('--use', action='append', default=[], metavar='Repo=X.Y.Z',
                             help='Consume a published dependency without releasing or checking it out')
    plan_parser.add_argument('--exclude-workbench', action='store_true',
                             help='Plan the kit and its upstreams without inspecting or releasing GitlabWorkSpace')
    for command in ('run', 'resume', 'status'):
        sub.add_parser(command).add_argument('run_id')
    args = parser.parse_args(argv)
    evidence = args.evidence_root or args.workspace / '.release-evidence'
    try:
        if args.action == 'assess':
            print(json.dumps(assess(args.workspace, args.repository, args.base), indent=2, ensure_ascii=False))
            return 0
        if args.action == 'plan':
            def parse_versions(items, option):
                values = {}
                for item in items:
                    if item.count('=') != 1:
                        raise ReleaseError(option + ' must be Repo=X.Y.Z')
                    name, version = item.split('=', 1)
                    version_tuple(version)
                    if name in values:
                        raise ReleaseError('Duplicate repository for ' + option + ': ' + name)
                    values[name] = version
                return values

            versions = parse_versions(args.version, '--version')
            if not versions:
                raise ReleaseError('Specify at least one --version Repo=X.Y.Z to select a release target')
            plan = make_plan(args.workspace, versions, GitHub(), exclude_workbench=args.exclude_workbench,
                             use=parse_versions(args.use, '--use'))
            if not any(row['selected'] for row in plan['repositories'].values()):
                print(json.dumps({'status': 'no-changes', 'repositories': list(SPECS)}, ensure_ascii=False))
                return 0
            journal = Journal(evidence, plan=plan)
            print(json.dumps({'runId': plan['id'], 'order': plan['order'], 'plan': str(journal.directory / 'plan.json')}, ensure_ascii=False))
        else:
            journal = Journal(evidence, run_id=args.run_id)
            if args.action == 'status':
                print(json.dumps(journal.state, ensure_ascii=False, indent=2))
            else:
                if Path(journal.plan['workspace']).resolve() != args.workspace.resolve():
                    raise ReleaseError('--workspace differs from the frozen plan')
                result = Runner(journal, GitHub()).run(resume=args.action == 'resume')
                print(json.dumps({'runId': args.run_id, 'status': result['status'], 'report': str(journal.directory / 'report.md')}, ensure_ascii=False))
        return 0
    except (ReleaseError, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, subprocess.SubprocessError, urllib.error.URLError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

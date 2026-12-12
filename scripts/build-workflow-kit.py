from __future__ import annotations

import hashlib
import io
import json
import lzma
import os
import re
import stat
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "resources" / "offline-tools" / "sources"
PROFILE = ROOT / "resources" / "workflow-kit"
OUTPUT = ROOT / "resources" / "offline-tools"
DIST = ROOT / "dist"
KIT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
PACKAGE_ID = "gitlab-workspace-kit"
ROOT_NAME = "workflow-kit"
MAX_FILES = 12000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_EXPANDED_BYTES = 400 * 1024 * 1024
KIT_SKILLS = ("output-style", "wk-goal", "wk-plan", "wk-build", "wk-verify", "wk-project")

PINNED_SOURCES = ({'id': 'codebase-wiki',
  'repository': 'code-base-llm-wiki',
  'asset': 'codebase-llm-wiki-codex.zip',
  'filename': 'codebase-llm-wiki-codex-0.8.4.zip',
  'version': '0.8.4',
  'sha256': '8bf03b9f6ca83fc7a38b8a78129624a764960c64b6cf3b33eae77e2a1562f44f',
  'root': 'codebase-llm-wiki-codex-0.8.4'},
 {'id': 'merge-reviewer',
  'repository': 'MergeReviewer',
  'asset': 'merge-reviewer-0.27.4-candidate-3df6f10c5f76.zip',
  'filename': 'merge-reviewer-0.27.4-candidate-3df6f10c5f76.zip',
  'version': '0.27.4',
  'sha256': '1edf36d8203ae91e4ce7f9ccbc9b65cb2b37f038acc4a9165d4099e9c4a6f875'},
 {'id': 'release-reviewer',
  'repository': 'ReleaseReviewer',
  'asset': 'release-reviewer-0.13.1.zip',
  'filename': 'release-reviewer-0.13.1.zip',
  'version': '0.13.1',
  'sha256': 'e035d3be92f3ce8d680326552d2de9ae593a3cb0b4b97d320939d38deaac28a2',
  'minimum_version': '0.12.0',
  'payload_sha256': 'a894faf27a0aad4310da041e0a07cd77f44972c2be0415efffe2216c3c685060'},
 {'id': 'commit-reviewer',
  'repository': 'CommitReviewer',
  'asset': 'commit-reviewer-0.2.0.zip',
  'filename': 'commit-reviewer-0.2.0.zip',
  'version': '0.2.0',
  'sha256': '50a02d11156cb3bbee86e06d5351787b5aa0685b231905cb10a6d2084c7a85a7'},
 {'id': 'bmad-method',
  'repository': 'bmad-code-org/BMAD-METHOD',
  'asset': 'bmad-method-7.2.0-codex.zip',
  'filename': 'bmad-method-7.2.0-codex.zip',
  'version': '7.2.0',
  'sha256': '49b2c98dce5c8c112c75b1539781b5a4e7749aac16621f7b37152906c39f7c69',
  'root': 'bmad-method-7.2.0-codex'})


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def filesystem_path(path: Path) -> Path:
    """Use Windows extended paths so deep checkouts cannot hide inputs."""
    value = os.path.abspath(path)
    if os.name != 'nt' or value.startswith('\\\\?\\'):
        return Path(value)
    if value.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + value[2:])
    return Path('\\\\?\\' + value)


def regular_tree_files(root: Path):
    """Yield regular files without following links or swallowing read errors."""
    base = filesystem_path(root)
    info = base.lstat()
    reparse = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & reparse or not stat.S_ISDIR(info.st_mode):
        raise ValueError(f'Unsafe source directory: {root}')
    pending = [(base, PurePosixPath())]
    while pending:
        directory, relative = pending.pop()
        with os.scandir(directory) as stream:
            entries = sorted(stream, key=lambda entry: entry.name)
        for entry in entries:
            child = Path(entry.path)
            name = relative / entry.name
            info = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & reparse:
                raise ValueError(f'Source tree contains a link: {child}')
            if stat.S_ISDIR(info.st_mode):
                pending.append((child, name))
            elif stat.S_ISREG(info.st_mode):
                yield name, child


def source_summary(upstream: dict[str, dict[str, str]]) -> list[str]:
    """Keep human-readable source notes bound to the same pins as the payload."""
    compatibility = f"ReleaseReviewer minimum version {upstream['release-reviewer']['minimumVersion']} with payload SHA-256 {upstream['release-reviewer']['payloadSha256']}."
    return [
        compatibility,
        f"Native Codebase LLM Wiki {upstream['codebase-wiki']['version']} adds evidence-bound Archify visualizations. Node.js 18+ and a local browser are required to publish diagrams; installation remains offline. The Group overlay applies shared-Wiki and Repo/path evidence rules.",
        f"Native MergeReviewer {upstream['merge-reviewer']['version']} accepts one Repo and explicit base/head branches. Its own start/step/check/finish/status/cancel facade keeps MergeReviewSession/v1 jobs. The Skill agent applies Code Review defect criteria to the diff and evidence-linked consumers after start freezes base/head and all peer Repos' current local HEADs. It writes one Traditional Chinese report beginning with the conclusion and following the native five-section layout under the selected Repo's review-reports/ with 8-character commit IDs in the filename and full evidence validation.",
        f"Native ReleaseReviewer {upstream['release-reviewer']['version']} accepts one Repo and explicit base/head branches. Its own start/step/check/finish/status/cancel facade keeps ReleaseReviewSession/v1 jobs in an independent runtime. The Skill agent reviews diff-linked blockers and deployment dependencies using base/head and all peer Repos' current local HEADs frozen by start. It writes one Traditional Chinese report beginning with the conclusion and following the native five-section layout with an editable manual checklist under the selected Repo's review-reports/.",
        f"Native CommitReviewer {upstream['commit-reviewer']['version']} prepares staged Commit messages and checks MR readiness with its native inspect/verify/report CLI. It preserves fixed SHA evidence and manual confirmations, saves Traditional Chinese reports under the selected Repo review-reports/, and uses the current Codex model settings.",
        f"Official BMAD Method {upstream['bmad-method']['version']} includes the pinned Codex Core Tools and Method skills, module records, shared runtime and offline Python wheels. The BMAD component supports bundled and external installations.",
    ]


def checked_path(raw: str) -> PurePosixPath:
    if not raw or "\\" in raw or "\x00" in raw:
        raise ValueError("封裝包含無效路徑。")
    result = PurePosixPath(raw)
    if result.is_absolute() or not result.parts or any(part in ("", ".", "..") for part in result.parts):
        raise ValueError("封裝包含不安全路徑。")
    if any(part.endswith((".", " ")) or any(char in part for char in '<>:"|?*') for part in result.parts):
        raise ValueError("封裝包含 Windows 不支援的檔名。")
    if any(part.casefold().split(".", 1)[0] in {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))} for part in result.parts):
        raise ValueError("封裝包含 Windows 保留檔名。")
    return result


def checked_zip(path: Path, expected_sha: str) -> tuple[dict[str, bytes], dict[str, bytes]]:
    if not path.is_file() or path.is_symlink() or digest(path.read_bytes()) != expected_sha:
        raise ValueError(f"{path.name} 遺失或 SHA-256 與固定來源不符。")
    selected: dict[str, bytes] = {}
    all_entries: dict[str, bytes] = {}
    seen: set[str] = set()
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if not members or len(members) > MAX_FILES:
            raise ValueError(f"{path.name} 檔案數量不符限制。")
        for member in members:
            relative = checked_path(member.filename.rstrip("/"))
            if member.flag_bits & 1:
                raise ValueError(f"{path.name} 含加密檔案。")
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"{path.name} 含連結。")
            if member.is_dir():
                continue
            key = relative.as_posix().casefold()
            if key in seen:
                raise ValueError(f"{path.name} 含重複路徑。")
            seen.add(key)
            if member.file_size > MAX_FILE_BYTES or member.compress_size and member.file_size / member.compress_size > 300:
                raise ValueError(f"{path.name} 含超過容量限制的檔案。")
            data = archive.read(member)
            if len(data) != member.file_size:
                raise ValueError(f"{path.name} 檔案長度驗證失敗。")
            all_entries[relative.as_posix()] = data
        root = next((item.get("root") for item in PINNED_SOURCES if item["filename"] == path.name), None)
        if root:
            prefix = f"{root}/"
            selected = {name[len(prefix):]: data for name, data in all_entries.items() if name.startswith(prefix)}
            if len(selected) != len(all_entries):
                raise ValueError(f"{path.name} 含來源目錄以外的檔案。")
        else:
            selected = all_entries
    return selected, all_entries


def compression(data: bytes) -> int:
    encoder = __import__("zlib").compressobj(9, __import__("zlib").DEFLATED, -15)
    return zipfile.ZIP_DEFLATED if len(encoder.compress(data) + encoder.flush()) < len(data) else zipfile.ZIP_STORED


def make_zip(entries: dict[str, bytes], destination: Path) -> None:
    with zipfile.ZipFile(destination, "w", allowZip64=True) as archive:
        for name, data in sorted(entries.items(), key=lambda item: (PurePosixPath(item[0]).suffix.casefold(), item[0].casefold(), item[0])):
            info = zipfile.ZipInfo(name, (2024, 1, 1, 0, 0, 0))
            info.compress_type = compression(data)
            info.create_system = 3
            info.external_attr = (0o100644 << 16)
            archive.writestr(info, data, compress_type=info.compress_type, compresslevel=9)


def make_tar_xz(entries: dict[str, bytes], destination: Path) -> None:
    filters = [{"id": lzma.FILTER_X86}, {"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME}]
    with destination.open("xb") as raw:
        with lzma.LZMAFile(raw, "w", format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64, filters=filters) as output:
            with tarfile.open(fileobj=output, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
                for name, data in sorted(entries.items(), key=lambda item: (PurePosixPath(item[0]).suffix.casefold(), item[0].casefold(), item[0])):
                    item = tarfile.TarInfo(name)
                    item.size = len(data)
                    item.mode = 0o644
                    item.mtime = item.uid = item.gid = 0
                    item.uname = item.gname = ""
                    archive.addfile(item, io.BytesIO(data))


def atomic_write(target: Path, content: bytes) -> None:
    temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def render_installer(manifest: dict, payload_files: dict[str, bytes]) -> bytes:
    """Render current and reviewed predecessor hashes into the shipped installer."""
    import ast
    import pprint
    trusted_path = PROFILE / "trusted-predecessors.json"
    if trusted_path.is_symlink() or not trusted_path.is_file():
        raise ValueError("Trusted predecessor metadata is missing or unsafe.")
    trusted = json.loads(trusted_path.read_text(encoding="utf-8"))
    if trusted.get("schema") != "gitlab-workspace-kit-predecessors/v1":
        raise ValueError("Unknown trusted predecessor metadata schema.")
    for update in trusted["local_updates"]:
        if digest(json.dumps(update["files"], ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")) != update["payload_sha256"]:
            raise ValueError("Reviewed local update hashes changed.")
    values = {
        "VERSION": KIT_VERSION,
        "UPSTREAM": {item["id"]: {**manifest["upstream"][item["id"]], "root": item.get("root", "")} for item in PINNED_SOURCES},
        "PROFILE_HASHES": manifest["customProfile"]["files"],
        "BMAD_RUNTIME_FILES": manifest["profiles"]["group"]["bmadFiles"],
        "BMAD_CONFIG_TEMPLATE": payload_files["payload/_bmad/config.toml"].decode("utf-8"),
        "BMAD_FILES_MANIFEST_TEMPLATE": None,
        "SOURCE_SUMMARY": manifest["sourceSummary"],
        "SPECIAL_RULES": manifest["customProfile"]["specialRules"],
        "AGENT_BLOCK_SHA256": digest((PROFILE / "group-instructions.md").read_text(encoding="utf-8").strip().encode("utf-8")),
        "OVERLAY_HASHES": {key: digest(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":")).encode("utf-8"))
                           for key, value in manifest["overlays"].items()},
        "CURRENT_PAYLOAD_SHA256": manifest["payloadSha256"],
        "CURRENT_SKILL_FILES": {p: h for p, h in manifest["files"].items()
                                if p.startswith(".agents/skills/") and not p.startswith(".agents/skills/codebase-wiki/")},
        "TRUSTED_PREDECESSORS": trusted,
        "PROFILE_MANIFESTS": manifest["profiles"],
        "WIKI_INSTALLED_VERSION_SHA256": manifest["wikiInstalledVersionSha256"],
        "KIT_EXTENSION_FILES": {p: h for p, h in manifest["files"].items()
                                if p in (".agents/gitlab-workspace-kit/run.py", ".agents/gitlab-workspace-kit/review_launch.py",
                                         ".agents/gitlab-workspace-kit/runner-capabilities.json")
                                or p.startswith((".agents/gitlab-workspace-kit/scripts/", ".agents/gitlab-workspace-kit/references/"))},
        "WIKI_CONFIG_FILES": {name: content.decode("utf-8").replace('mode = "framework"', 'mode = "coexist"').replace('mode = "target"', 'mode = "coexist"')
                              for name, content in _wiki_config_files().items()},
    }
    installer = ROOT / "resources/workflow-kit-installer.py"
    source = installer.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    edits = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in values:
                # Keep the growing trust catalog as Python literals so offline
                # status exporters can inspect it without executing the installer.
                # One record per line avoids indentation overhead for each file.
                formatted = pprint.pformat(values[name], width=110, sort_dicts=True)
                if name == "TRUSTED_PREDECESSORS":
                    parts = []
                    for key, value in sorted(values[name].items()):
                        if isinstance(value, list):
                            parts.append(f"    {key!r}: [\n" + "".join(f"        {item!r},\n" for item in value) + "    ],\n")
                        else:
                            parts.append(f"    {key!r}: {value!r},\n")
                    formatted = "{\n" + "".join(parts) + "}"
                edits.append((node.lineno - 1, node.end_lineno,
                              name + " = " + formatted + "\n"))
    if len(edits) != len(values):
        raise ValueError("Installer metadata assignments changed.")
    for start, end, replacement in reversed(edits):
        lines[start:end] = [replacement]
    return "".join(lines).encode("utf-8")


def apply_overlay(files: dict[str, bytes], overlay_id: str, overlay_root: Path,
                  destination_prefix: str = "", excluded=()) -> dict[str, object]:
    if filesystem_path(overlay_root).is_symlink() or not filesystem_path(overlay_root).is_dir():
        raise ValueError(f"Missing or unsafe {overlay_id} overlay directory: {overlay_root}")
    added: dict[str, str] = {}
    replaced: dict[str, dict[str, str]] = {}
    count = 0
    for relative_path, path in regular_tree_files(overlay_root):
        relative = relative_path.as_posix()
        if relative in excluded:
            continue
        if '__pycache__' in PurePosixPath(relative).parts or path.suffix in ('.pyc', '.pyo'):
            continue
        destination = f"{destination_prefix}{relative}" if destination_prefix else relative
        safe = checked_path(destination)
        payload_path = f"payload/{safe.as_posix()}"
        data = path.read_bytes()
        count += 1
        if count > MAX_FILES or len(data) > MAX_FILE_BYTES:
            raise ValueError(f"Overlay file limit exceeded: {destination}")
        if payload_path in files:
            replaced[destination] = {
                "upstream_sha256": digest(files[payload_path]),
                "overlay_sha256": digest(data),
            }
        else:
            added[destination] = digest(data)
        files[payload_path] = data
    if not added and not replaced:
        raise ValueError(f"Overlay contains no files: {overlay_id}")
    return {"added": added, "replaced": replaced}


def bmad_skill(name: str) -> bool:
    return name == "bmad" or name.startswith(("bmad-", "bmod-"))


def bmad_skill_path(name: str) -> bool:
    parts = name.split("/")
    return len(parts) > 2 and parts[:2] == [".agents", "skills"] and bmad_skill(parts[2])


def apply_bmad_runner_overlay(files: dict[str, bytes]) -> dict[str, object]:
    """Route every bundled BMAD markdown uv invocation through the shared runner."""
    replaced: dict[str, dict[str, str]] = {}
    wrapper = 'python -X utf8 -B "{skill-root}/../../gitlab-workspace-kit/run.py" -- uv run'
    for payload_path, data in sorted(list(files.items())):
        relative = payload_path.removeprefix("payload/")
        if not bmad_skill_path(relative) or not relative.endswith((".md", "/help/routing.toml")):
            continue
        text = data.decode("utf-8")
        if relative.endswith(".md"):
            updated, count = re.subn(r"\buv run\b", wrapper, text)
        else:
            status_wrapper = 'python -X utf8 -B "{project-root}/.agents/gitlab-workspace-kit/run.py" -- uv run'
            updated, count = re.subn(r"(?m)(?<=^status_script = ')uv run\b", status_wrapper, text)
        if not count:
            continue
        updated_data = updated.encode("utf-8")
        replaced[relative] = {
            "upstream_sha256": digest(data),
            "overlay_sha256": digest(updated_data),
        }
        files[payload_path] = updated_data
    if not replaced:
        raise ValueError("Pinned BMAD Skills contain no uv commands to route through the common runner.")
    return {"added": {}, "replaced": replaced}


def _wiki_config_files() -> dict[str, bytes]:
    source = next(item for item in PINNED_SOURCES if item["id"] == "codebase-wiki")
    selected, _ = checked_zip(SOURCES / source["filename"], source["sha256"])
    return {name: selected[name] for name in (".codex/config.toml", ".codex/hooks.json")}


def kit_skill_files() -> dict[str, bytes]:
    """Collect kit-owned Skills once for both profiles without modifying upstream."""
    files: dict[str, bytes] = {}
    source_root = filesystem_path(PROFILE / "skills")
    if source_root.is_symlink() or getattr(source_root, "is_junction", lambda: False)() or not source_root.is_dir():
        raise ValueError("Missing or unsafe kit Skills directory")
    for name in KIT_SKILLS:
        directory = source_root / name
        if directory.is_symlink() or getattr(directory, "is_junction", lambda: False)() or not directory.is_dir():
            raise ValueError(f"Missing or unsafe kit Skill: {name}")
        if not (directory / "SKILL.md").is_file():
            raise ValueError(f"Kit Skill is missing SKILL.md: {name}")
        for relative_path, path in regular_tree_files(directory):
            if "__pycache__" in relative_path.parts or path.suffix in (".pyc", ".pyo"):
                continue
            relative = checked_path(relative_path.as_posix())
            data = path.read_bytes()
            if len(data) > MAX_FILE_BYTES:
                raise ValueError(f"Kit Skill resource exceeds file limit: {path}")
            files[f".agents/skills/{name}/{relative}"] = data
    return files




def build(*, sync_installer: bool = False, source_repos: list[str] | None = None) -> dict[str, object]:
    import importlib.util
    spec = importlib.util.spec_from_file_location('kit_source_check', ROOT / 'scripts/workflow-kit-sources.py')
    source_checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source_checker)
    source_checker.check(source_checker.parse_source_repos(source_repos or []))
    snapshots = json.loads(source_checker.SNAPSHOTS.read_text(encoding='utf-8'))['sources']
    files: dict[str, bytes] = {}
    upstream: dict[str, dict[str, str]] = {}
    for source in PINNED_SOURCES:
        archive_path = SOURCES / source["filename"]
        selected, all_entries = checked_zip(archive_path, source["sha256"])
        upstream[source["id"]] = {
            "repository": source["repository"],
            "asset": source["asset"],
            "version": source["version"],
            "sha256": source["sha256"],
        }
        if source["id"] == "release-reviewer":
            upstream[source["id"]].update(minimumVersion=source["minimum_version"], payloadSha256=source["payload_sha256"])
        if source["id"] == "codebase-wiki":
            skill_prefix = ".agents/skills/codebase-wiki/"
            skill_files = {name[len(skill_prefix):]: data for name, data in selected.items() if name.startswith(skill_prefix)}
            if not skill_files or "SKILL.md" not in skill_files or "scripts/install-framework.py" not in skill_files:
                raise ValueError("Codebase LLM Wiki Release 缺少 Codex Skill 或 installer。")
            for name, data in skill_files.items():
                files[f"payload/.agents/skills/codebase-wiki/{name}"] = data
            for name, data in selected.items():
                files[f"framework/{name}"] = data
        elif source["id"] == "bmad-method":
            skill_files = {name: data for name, data in selected.items()
                           if bmad_skill_path(name)}
            runtime_files = {name: data for name, data in selected.items()
                             if name.startswith("_bmad/")}
            approved = set()
            for code in ("core-tools", "method"):
                record = f"bmod-{code}"
                module = tomllib.loads(skill_files[f".agents/skills/{record}/bmod.toml"].decode("utf-8"))["bmod"]
                if (module["code"], module["version"]) != (code, source["version"]):
                    raise ValueError(f"Unexpected pinned BMAD module: {record}")
                approved.update((record, *module["skills"]))
            skill_names = {PurePosixPath(name).parts[2] for name in skill_files}
            if (skill_names != approved or any(f".agents/skills/{name}/SKILL.md" not in skill_files for name in approved)
                    or "_bmad/config.toml" not in runtime_files or set(skill_files) | set(runtime_files) != set(selected)):
                raise ValueError("Pinned BMAD release differs from the declared Core Tools and Method inventory.")
            files.update({f"payload/{name}": data for name, data in selected.items()})
        else:
            prefix = source["id"] + "/"
            skill_files = {name[len(prefix):]: data for name, data in selected.items() if name.startswith(prefix)}
            if len(skill_files) != len(selected) or not skill_files or "SKILL.md" not in skill_files:
                raise ValueError(f"{source['repository']} Release 結構無效。")
            if source["id"] == "release-reviewer":
                actual_version = skill_files.get("VERSION", b"").decode("utf-8").strip()
                numeric = lambda value: tuple(int(part) for part in value.split("."))
                if actual_version != source["version"] or numeric(actual_version) < numeric(source["minimum_version"]):
                    raise ValueError("Pinned ReleaseReviewer does not meet the declared minimum version.")
                rows = [[name, digest(data)] for name, data in sorted(skill_files.items(), key=lambda item: item[0].encode("utf-8"))]
                actual_payload = digest(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                if actual_payload != source["payload_sha256"]:
                    raise ValueError("Pinned ReleaseReviewer payload hash does not match the declared compatibility hash.")
            for name, data in skill_files.items():
                files[f"payload/.agents/skills/{source['id']}/{name}"] = data
        files[f"sources/{source['asset']}"] = archive_path.read_bytes()

    bmad_runner_overlay = apply_bmad_runner_overlay(files)

    # Common extensions live outside native Skills so both profiles share the runner.
    common = PROFILE / "common"
    for relative_path, path in regular_tree_files(common):
        if "__pycache__" not in relative_path.parts and path.suffix not in (".pyc", ".pyo"):
            relative = checked_path(relative_path.as_posix())
            files[f"payload/.agents/gitlab-workspace-kit/{relative}"] = path.read_bytes()

    for name, data in kit_skill_files().items():
        destination = f"payload/{name}"
        if destination in files:
            raise ValueError(f"Kit Skill conflicts with upstream: {name}")
        files[destination] = data

    overlay_root = PROFILE / "overlays"
    archify_no_hardlink_overlay = apply_overlay(
        files, "archify-no-hardlink", overlay_root / "archify-no-hardlink",
    )

    native_payload = {name[len("payload/"):]: data for name, data in files.items() if name.startswith("payload/")}
    for source, destination in (("profile.md", "profile.md"), ("repository-instructions.md", "group-instructions.md"), ("legacy-cleanup.md", "legacy-cleanup.md")):
        native_payload[".agents/gitlab-workspace-kit/" + destination] = (PROFILE / source).read_bytes()

    overlays = {
        "codebase-wiki": apply_overlay(
            files, "codebase-wiki", overlay_root / "codebase-wiki",
        ),
        "archify-no-hardlink": archify_no_hardlink_overlay,
        "bmad-runner": bmad_runner_overlay,
    }

    for name in ("profile.md", "group-instructions.md", "legacy-cleanup.md"):
        source_path = PROFILE / name
        if not source_path.is_file() or source_path.is_symlink():
            raise ValueError(f"GitLab Workspace profile file is missing: {name}")
        files[f"payload/.agents/gitlab-workspace-kit/{name}"] = source_path.read_bytes()

    skill_names = sorted({PurePosixPath(name).parts[3] for name in files
                          if name.startswith("payload/.agents/skills/")})
    total = sum(len(value) for value in files.values())
    if len(files) > MAX_FILES or total > MAX_EXPANDED_BYTES:
        raise ValueError("組合包解壓容量超過限制。")
    manifest: dict[str, object] = {
        "schema": "gitlab-workspace-kit/v1",
        "package": PACKAGE_ID,
        "version": KIT_VERSION,
        "workspaceContract": 2,
        "upstream": upstream,
        "sourceSnapshots": {tool: {key: record[key] for key in ('sourceKind', 'commit', 'dirty', 'treeSha256', 'archiveSha256')}
                            for tool, record in snapshots.items()},
        "reviewerRequirements": {
            "release-reviewer": {
                "minimumVersion": upstream["release-reviewer"]["minimumVersion"],
                "payloadSha256": upstream["release-reviewer"]["payloadSha256"],
            }
        },
        "overlays": overlays,
        "sourceSummary": source_summary(upstream),
        "customProfile": {
            "name": "GitlabWorkSpace",
            "knowledgeRoot": "wiki/",
            "specialRules": {
                "sourceReferences": "Repo/path",
                "mergeRequestReview": "branch-review-handoff-manual-comment",
                "releaseReview": "entry-branches-diff-linked-local-heads-v3-single-repo-report",
            },
            "files": {name: digest(files[f"payload/.agents/gitlab-workspace-kit/{name}"]) for name in ("profile.md", "group-instructions.md", "legacy-cleanup.md")}
        },
        "skills": skill_names,
        "files": {name[len("payload/"):]: digest(data) for name, data in sorted(files.items()) if name.startswith("payload/")},
    }
    manifest["payloadSha256"] = digest(json.dumps(
        manifest["files"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8"))
    capabilities = sorted(["ba-verification", "functional-exploration", "ingest", "query", "lint", "audit", "adr", "synthesis",
                           "business-analysis", "system-analysis", "system-design", "notebooklm-export", "archaeology",
                           "merge-repo", "release-review", "commit-draft", "mr-precheck", "commit-identity-freshness-v2", "bmad-workflow", "bmad-entrypoints", "visualize"])
    native_hashes = {name: digest(data) for name, data in sorted(native_payload.items())}
    manifest["capabilities"] = capabilities
    manifest["wikiInstalledVersionSha256"] = digest(files["framework/VERSION"])
    base_profile_metadata = {
        "profileHashes": manifest["customProfile"]["files"], "skills": skill_names,
        "capabilities": capabilities,
    }
    bmad_files = {name: value for name, value in manifest["files"].items() if name.startswith("_bmad/")}
    group_profile = {"files": manifest["files"], "payloadSha256": manifest["payloadSha256"], "overlays": overlays,
                     **base_profile_metadata, "bmadFiles": bmad_files,
                     "agentBlockSha256": digest((PROFILE / "group-instructions.md").read_text(encoding="utf-8").strip().encode("utf-8"))}
    repository_profile = {"files": native_hashes,
                          "payloadSha256": digest(json.dumps(native_hashes, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
                          "overlays": {"archify-no-hardlink": archify_no_hardlink_overlay,
                                       "bmad-runner": bmad_runner_overlay}, **base_profile_metadata,
                          "profileHashes": {name: native_hashes[".agents/gitlab-workspace-kit/" + name] for name in ("profile.md", "group-instructions.md", "legacy-cleanup.md")},
                          "bmadFiles": bmad_files,
                          "agentBlockSha256": digest(native_payload[".agents/gitlab-workspace-kit/group-instructions.md"].decode("utf-8").replace('\r\n', '\n').replace('\r', '\n').strip().encode("utf-8"))}
    for profile in (group_profile, repository_profile):
        if profile["overlays"]:
            external_files = {name: value for name, value in profile["files"].items()
                              if not name.startswith("_bmad/") and not bmad_skill_path(name)}
            external_skills = [name for name in profile["skills"] if not bmad_skill(name)]
            external_capabilities = [name for name in profile["capabilities"] if name not in ("bmad-workflow", "bmad-entrypoints")]
            external_overlays = {name: value for name, value in profile["overlays"].items()
                                 if name != "bmad-runner"}
            profile["variants"] = {"external": {
                "files": external_files,
                "payloadSha256": digest(json.dumps(external_files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
                "overlays": external_overlays, "profileHashes": profile["profileHashes"],
                "skills": external_skills, "capabilities": external_capabilities,
                "agentBlockSha256": profile["agentBlockSha256"],
            }}
        else:
            external_files = {name: value for name, value in profile["files"].items()
                              if not name.startswith("_bmad/") and not bmad_skill_path(name)}
            external_skills = [name for name in profile["skills"] if not bmad_skill(name)]
            external_capabilities = [name for name in profile["capabilities"] if name not in ("bmad-workflow", "bmad-entrypoints")]
            profile["variants"] = {"external": {
                "files": external_files,
                "payloadSha256": digest(json.dumps(external_files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
                "overlays": {}, "profileHashes": profile["profileHashes"],
                "skills": external_skills, "capabilities": external_capabilities,
                "agentBlockSha256": profile["agentBlockSha256"],
            }}
    manifest["profiles"] = {"group": group_profile, "repository": repository_profile}
    for name, content in native_payload.items():
        files["repository-payload/" + name] = content
    if len(files) > MAX_FILES or sum(len(value) for value in files.values()) > MAX_EXPANDED_BYTES:
        raise ValueError("Combined workflow profiles exceed archive limits.")
    installer_bytes = render_installer(manifest, files)
    entries = {f"{ROOT_NAME}/{name}": data for name, data in files.items()}
    entries[f"{ROOT_NAME}/manifest.json"] = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    entries[f'{ROOT_NAME}/install.py'] = installer_bytes
    readme_bytes = (ROOT / 'README.md').read_bytes()
    entries[f'{ROOT_NAME}/README.md'] = readme_bytes.replace(b'\r\n', b'\n').replace(b'\r', b'\n')
    OUTPUT.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)
    archive = OUTPUT / "workflow-kit.tar.xz"
    external_zip = DIST / f"{PACKAGE_ID}-{KIT_VERSION}.zip"
    archive_fd, archive_name = tempfile.mkstemp(prefix="workflow-kit-", suffix=".tar.xz", dir=OUTPUT)
    zip_fd, zip_name = tempfile.mkstemp(prefix="workflow-kit-", suffix=".zip", dir=DIST)
    os.close(archive_fd)
    os.close(zip_fd)
    temporary_archive = Path(archive_name)
    temporary_zip = Path(zip_name)
    temporary_archive.unlink()
    temporary_zip.unlink()
    try:
        make_tar_xz(entries, temporary_archive)
        make_zip(entries, temporary_zip)
        for part, expected in (('payload', manifest['files']),
                               ('repository-payload', manifest['profiles']['repository']['files'])):
            if (expected != _payload_hashes_from_archive(temporary_archive, ROOT_NAME, part)
                    or expected != _payload_hashes_from_zip(temporary_zip, ROOT_NAME, part)):
                raise ValueError(f'Release archives differ from the {part} manifest.')
        archive_sha = digest(temporary_archive.read_bytes())
        zip_sha = digest(temporary_zip.read_bytes())
        atomic_write(archive, temporary_archive.read_bytes())
        atomic_write(external_zip, temporary_zip.read_bytes())
        index = {
            "schema": "gitlab-workspace-kit-bundle/v1",
            "package": PACKAGE_ID,
            "version": KIT_VERSION,
            "archive": archive.name,
            "format": "tar.xz",
            "archiveSha256": archive_sha,
            "releaseZip": external_zip.name,
            "releaseZipSha256": zip_sha,
            "workspaceContract": 2,
            "upstream": upstream,
            "overlays": overlays,
            "skills": skill_names,
            "payloadFiles": len(manifest["files"]),
            "payloadSha256": manifest["payloadSha256"],
            "profiles": list(manifest["profiles"]),
        }
        atomic_write(OUTPUT / "manifest.json", (json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        installer_name = f'workflowkit-installer-{KIT_VERSION}.py'
        atomic_write(DIST / installer_name, installer_bytes)
        release = {
            'schema': 'workflowkit-release/v1', 'package': PACKAGE_ID,
            'version': KIT_VERSION, 'workspaceContract': 2, 'installerApi': 2, 'statusApi': 1,
            'minimumExtensionVersion': '0.49.0',
            'profiles': ['group', 'repository'], 'skills': skill_names,
            'assets': {
                'package': {'name': external_zip.name, 'size': temporary_zip.stat().st_size, 'sha256': zip_sha},
                'installer': {'name': installer_name, 'size': len(installer_bytes), 'sha256': digest(installer_bytes)},
            },
        }
        atomic_write(DIST / 'release.json', (json.dumps(release, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8'))
        names = sorted((external_zip.name, installer_name, 'release.json'))
        atomic_write(DIST / 'SHA256SUMS', ''.join(f'{digest((DIST / name).read_bytes())}  {name}\n' for name in names).encode('ascii'))
    finally:
        temporary_archive.unlink(missing_ok=True)
        temporary_zip.unlink(missing_ok=True)
    if sync_installer:
        installer_path = ROOT / 'resources/workflow-kit-installer.py'
        if installer_path.read_bytes() != installer_bytes:
            atomic_write(installer_path, installer_bytes)
    return {"ok": True, "archive": str(archive.relative_to(ROOT)), "releaseZip": str(external_zip.relative_to(ROOT)),
            "bytes": archive.stat().st_size, "sha256": archive_sha, "releaseZipSha256": zip_sha, "files": len(files)}


def _payload_hashes_from_archive(path: Path, root: str, payload: str = 'payload') -> dict[str, str]:
    output: dict[str, str] = {}
    prefix = f"{root}/{payload}/"
    with tarfile.open(path, "r:xz") as bundle:
        for member in bundle:
            if not member.isfile():
                raise ValueError("內附 TAR.XZ 含非一般檔案。")
            name = checked_path(member.name).as_posix()
            if name.startswith(prefix):
                stream = bundle.extractfile(member)
                if stream is None:
                    raise ValueError("無法讀取內附 Group payload。")
                output[name[len(prefix):]] = digest(stream.read(MAX_FILE_BYTES + 1))
    return output


def _payload_hashes_from_zip(path: Path, root: str, payload: str = 'payload') -> dict[str, str]:
    output: dict[str, str] = {}
    prefix = f"{root}/{payload}/"
    with zipfile.ZipFile(path) as bundle:
        for member in bundle.infolist():
            name = checked_path(member.filename.rstrip("/")).as_posix()
            if name.startswith(prefix) and not member.is_dir():
                output[name[len(prefix):]] = digest(bundle.read(member))
    return output


if __name__ == "__main__":
    try:
        import argparse
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--validate-local-sources', action='store_true',
                            help='Compare the pinned archives with explicitly supplied source checkouts.')
        parser.add_argument('--source-repo', action='append', default=[], metavar='TOOL=PATH')
        parser.add_argument('--sync-installer', action='store_true',
                            help='Update the tracked installer after assembling and verifying the bundle.')
        args = parser.parse_args()
        if args.validate_local_sources and not args.source_repo:
            parser.error('--validate-local-sources requires --source-repo TOOL=PATH')
        print(json.dumps(build(sync_installer=args.sync_installer, source_repos=args.source_repo), ensure_ascii=False))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        raise SystemExit(1)

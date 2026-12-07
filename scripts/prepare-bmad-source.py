"""Prepare the pinned official BMAD source and Codex runtime snapshots."""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = "7.2.0"
COMMIT = "c978bf8542c3f13f734dc70356266d40514c3a94"
MODULES = ("core-tools", "method")
SOURCE_ROOT = ROOT / ".tmp" / f"bmad-method-v{VERSION}"
SOURCE_DIR = ROOT / "resources" / "offline-tools" / "sources"
SOURCE_FILE = SOURCE_DIR / f"bmad-method-{VERSION}-source.zip"
PAYLOAD_FILE = SOURCE_DIR / f"bmad-method-{VERSION}-codex.zip"
METADATA_FILE = ROOT / "resources" / "bmad" / "source.json"
SOURCE_PREFIX = f"BMAD-METHOD-{VERSION}/"
PAYLOAD_PREFIX = f"bmad-method-{VERSION}-codex/"
DEPENDENCIES = (
    ("pyyaml", "6.0.4", "pyyaml-6.0.4.tar.gz",
     "e24bf71af8a432d7808fabff134d38dfe16d3cbb41f2873bb4b1e42422de0a1a", "lib", {"yaml", "_yaml"}),
    ("jinja2", "3.1.6", "jinja2-3.1.6-py3-none-any.whl",
     "85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67", "", set()),
    ("markupsafe", "3.0.3", "markupsafe-3.0.3.tar.gz",
     "722695808f4b6457b320fdc131280796bdceb04ab50fe1795cd540799ebe1698", "src", {"markupsafe"}),
)
MAX_FILES = 12000
MAX_EXPANDED_BYTES = 400 * 1024 * 1024


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def checked_path(value: str) -> str:
    if not value or "\\" in value or "\x00" in value:
        raise ValueError(f"Unsafe BMAD archive path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"Unsafe BMAD archive path: {value!r}")
    if any(part[-1:] in (".", " ") or any(char in part for char in '<>:"|?*') for part in path.parts):
        raise ValueError(f"Unsupported Windows path in BMAD source: {value!r}")
    if any(re.fullmatch(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part, re.IGNORECASE)
           for part in path.parts):
        raise ValueError(f"Reserved Windows path in BMAD source: {value!r}")
    return path.as_posix()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def zip_entries(entries: dict[str, bytes], prefix: str = "") -> bytes:
    if not entries or len(entries) > MAX_FILES or sum(map(len, entries.values())) > MAX_EXPANDED_BYTES:
        raise ValueError("BMAD source snapshot exceeds package limits.")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", allowZip64=True) as archive:
        for name, content in sorted(entries.items(), key=lambda item: (PurePosixPath(item[0]).suffix.casefold(), item[0].casefold(), item[0])):
            checked = checked_path(name)
            info = zipfile.ZipInfo(prefix + checked, (2024, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            compressor = zipfile.ZIP_DEFLATED if len(content) > 512 else zipfile.ZIP_STORED
            archive.writestr(info, content, compress_type=compressor, compresslevel=9)
    return output.getvalue()


def make_zip(entries: dict[str, bytes], path: Path, prefix: str) -> bytes:
    data = zip_entries(entries, prefix)
    atomic_write(path, data)
    return data


def source_entries(path: Path, expected_prefix: str) -> tuple[dict[str, bytes], set[str]]:
    result: dict[str, bytes] = {}
    links: set[str] = set()
    seen: set[str] = set()
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if not members or len(members) > MAX_FILES:
            raise ValueError("Official BMAD source archive is empty or too large.")
        for member in members:
            name = checked_path(member.filename.rstrip("/"))
            if member.is_dir():
                continue
            if not name.startswith(expected_prefix):
                raise ValueError(f"Official archive escaped its root: {name}")
            key = name[len(expected_prefix):]
            if not key or key in seen:
                raise ValueError(f"Duplicate or empty BMAD archive path: {name}")
            seen.add(key)
            mode = member.external_attr >> 16
            content = archive.read(member)
            if len(content) != member.file_size:
                raise ValueError(f"Truncated BMAD archive member: {name}")
            if mode & 0o170000 == 0o120000:
                target = content.decode("utf-8")
                if not target or PurePosixPath(target).is_absolute() or "\\" in target or "\x00" in target:
                    raise ValueError(f"Unsafe official BMAD source link: {name}")
                stack = list(PurePosixPath(key).parent.parts)
                for part in PurePosixPath(target).parts:
                    if part == "..":
                        if not stack:
                            raise ValueError(f"Official BMAD source link escapes its root: {name}")
                        stack.pop()
                    elif part not in ("", "."):
                        stack.append(part)
                links.add(key)
            result[key] = content
    return result, links


def source_from_checkout(source_root: Path) -> tuple[dict[str, bytes], set[str], bytes]:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-c", f"safe.directory={source_root.resolve()}", "-C", str(source_root), *args],
                                       text=True, encoding="utf-8", stderr=subprocess.PIPE).strip()

    commit = git("rev-parse", "HEAD")
    if commit != COMMIT:
        raise ValueError(f"Expected BMAD commit {COMMIT}, found {commit}.")
    if git("-c", "core.fsmonitor=false", "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("The pinned official BMAD checkout contains tracked changes.")
    raw = subprocess.check_output(["git", "-c", f"safe.directory={source_root.resolve()}", "-C", str(source_root),
                                   "archive", "--format=zip", "--prefix=" + SOURCE_PREFIX, "HEAD"])
    temporary = SOURCE_DIR / f".bmad-source-{os.getpid()}.zip"
    try:
        atomic_write(temporary, raw)
        entries, links = source_entries(temporary, SOURCE_PREFIX)
        return entries, links, raw
    finally:
        temporary.unlink(missing_ok=True)


def pinned_dependency(path: Path, expected_hash: str) -> bytes:
    data = path.read_bytes()
    if digest(data) != expected_hash:
        raise ValueError(f"Dependency source does not match its PyPI pin: {path.name}")
    return data


def pure_wheel(sdist: bytes, distribution: str, version: str, library: str,
               package_names: set[str]) -> bytes:
    """Pack the unmodified Python implementation and metadata from a verified sdist."""
    prefix = f"{distribution}-{version}/"
    metadata = f"{distribution}-{version}.dist-info"
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(sdist), mode="r:gz") as archive:
        for member in archive:
            name = checked_path(member.name)
            if not member.isfile() or not name.startswith(prefix):
                continue
            relative = name.removeprefix(prefix)
            package_path = PurePosixPath(relative.removeprefix(library + "/"))
            if relative == "PKG-INFO":
                destination = f"{metadata}/METADATA"
            elif relative in ("LICENSE", "LICENSE.txt", "LICENSE.rst"):
                destination = f"{metadata}/licenses/{relative}"
            elif (relative.startswith(library + "/") and package_path.parts[0] in package_names
                  and (package_path.suffix in (".py", ".pyi") or package_path.name == "py.typed")):
                destination = package_path.as_posix()
            else:
                continue
            stream = archive.extractfile(member)
            if destination in files or stream is None:
                raise ValueError(f"Invalid wheel input: {name}")
            files[destination] = stream.read()
    if (not all(f"{name}/__init__.py" in files for name in package_names)
            or f"{metadata}/METADATA" not in files
            or not any(name.startswith(f"{metadata}/licenses/") for name in files)):
        raise ValueError(f"PyPI source omits the pure Python package or its distribution metadata: {distribution}")
    files[f"{metadata}/WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: WorkflowKit\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    ).encode("ascii")
    record_path = f"{metadata}/RECORD"
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    for name, content in sorted(files.items()):
        checksum = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode("ascii")
        writer.writerow((name, "sha256=" + checksum, len(content)))
    writer.writerow((record_path, "", ""))
    files[record_path] = output.getvalue().encode("utf-8")
    return zip_entries(files)


def validate_runtime_dependencies(files: dict[str, bytes]) -> None:
    expected = {"pyyaml>=6.0.2,<7", "jinja2>=3.1"}
    actual = set()
    for name, content in files.items():
        if name.endswith(".py"):
            lines = content.decode("utf-8").splitlines()
            if "# /// script" not in lines:
                continue
            start = lines.index("# /// script") + 1
            end = lines.index("# ///", start)
            block = "\n".join(line.removeprefix("#").removeprefix(" ") for line in lines[start:end])
            actual.update(tomllib.loads(block).get("dependencies", ()))
    if actual != expected:
        raise ValueError(f"Unhandled runtime dependencies in pinned BMAD: {sorted(actual)}")


def install_bmad(source: dict[str, bytes], source_links: set[str], scratch: Path) -> dict[str, bytes]:
    project = scratch / "WorkflowKitProject"
    skills = project / ".agents/skills"
    for code in MODULES:
        record = f"bmod-{code}"
        prefix = f"skills/{code}/"
        module = tomllib.loads(source[f"{prefix}{record}/bmod.toml"].decode("utf-8"))["bmod"]
        if (module["code"], module["version"]) != (code, VERSION):
            raise ValueError(f"Unexpected official module identity: {record}")
        inventory = {record, *module["skills"]}
        selected = {name.removeprefix(prefix): content for name, content in source.items()
                    if name.startswith(prefix) and name.removeprefix(prefix).split("/", 1)[0] in inventory}
        if (any(prefix + name in source_links for name in selected)
                or {name.split("/", 1)[0] for name in selected if name.endswith("/SKILL.md")} != inventory):
            raise ValueError(f"Invalid upstream skill files: {record}")
        for name, content in selected.items():
            destination = skills / checked_path(name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith("/bmod.toml"):
                content = re.sub(
                    rb'(?m)^(update_source|source) = "github:bmad-code-org/BMAD-METHOD/skills/(core-tools|method)"$',
                    rb'\1 = "file:.agents/skills"', content,
                )
            destination.write_bytes(content)
    answers = scratch / "module-answers.toml"
    answers.write_text('[modules."core-tools"]\ndesign_system = ""\n[modules.method]\nrepo_topology = "polyrepo"\n',
                       encoding="utf-8")
    skill = skills / "bmad"
    completed = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(skill / "scripts/setup.py"), "--project-root", str(project),
         "--skill", str(skill), "--root", str(skills), "--module-answers", str(answers)],
        cwd=project, capture_output=True, text=True, encoding="utf-8",
    )
    if completed.returncode:
        raise ValueError(f"Official BMAD setup failed: {completed.stderr.strip() or completed.stdout.strip()}")
    report = json.loads(completed.stdout)
    if report.get("unmet_requirements") or report.get("config_questions"):
        raise ValueError(f"Official BMAD setup left pending requirements: {report}")
    files = {path.relative_to(project).as_posix(): path.read_bytes()
             for directory in (project / "_bmad", skills) for path in directory.rglob("*")
             if path.is_file() and "__pycache__" not in path.parts}
    if ("_bmad/config.toml" not in files or "_bmad/method/scripts/tickets.py" not in files
            or "_bmad/scripts/render_skill.py" not in files):
        raise ValueError("Official BMAD setup did not install the expected runtime.")
    validate_runtime_dependencies(files)
    for license_name in ("LICENSE", "TRADEMARK.md"):
        files[f"_bmad/_licenses/{license_name}"] = source[license_name]
    return files


def dependency_files(inputs: Path) -> tuple[dict[str, bytes], dict[str, dict[str, str]]]:
    files, provenance = {}, {}
    for distribution, version, filename, checksum, library, packages in DEPENDENCIES:
        original = pinned_dependency(inputs / filename, checksum)
        wheel = pure_wheel(original, distribution, version, library, packages) if library else original
        name = f"{distribution}-{version}-py3-none-any.whl"
        files[f"_bmad/_workflowkit_wheels/{name}"] = wheel
        provenance[name] = {"source": filename, "sourceSha256": checksum, "wheelSha256": digest(wheel)}
    return files, provenance


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=SOURCE_ROOT,
                        help="Clean pinned official BMAD checkout")
    parser.add_argument("--dependency-sources", type=Path, default=ROOT / ".tmp",
                        help="Directory of the pinned PyPI source files")
    args = parser.parse_args()
    try:
        source, source_links, source_archive = source_from_checkout(args.source_root.resolve())
        scratch_root = ROOT / ".tmp"
        scratch_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bmad-method-source-", dir=scratch_root) as temporary:
            payload = install_bmad(source, source_links, Path(temporary))
        wheels, wheel_provenance = dependency_files(args.dependency_sources.resolve())
        payload.update(wheels)
        SOURCE_DIR.mkdir(parents=True, exist_ok=True)
        atomic_write(SOURCE_FILE, source_archive)
        payload_archive = make_zip(payload, PAYLOAD_FILE, PAYLOAD_PREFIX)
        hashes = {name: digest(content) for name, content in sorted(source.items())}
        payload_hashes = {name: digest(content) for name, content in sorted(payload.items())}
        skills = {PurePosixPath(name).parts[2] for name in payload if name.startswith(".agents/skills/")}
        repository = "https://github.com/bmad-code-org/BMAD-METHOD"
        metadata = {
            "schema": "gitlab-workspace-bmad-source/v1",
            "id": "bmad-method",
            "version": VERSION,
            "commit": COMMIT,
            "repository": repository,
            "sourceUrl": f"{repository}/tree/{COMMIT}",
            "releaseUrl": f"{repository}/releases/tag/v{VERSION}",
            "documentationUrl": f"{repository}/blob/v{VERSION}/docs/start/install-bmad.md",
            "sourceKind": "official-git-archive",
            "officialArchive": SOURCE_FILE.name,
            "officialArchiveSha256": digest(source_archive),
            "sourceTreeSha256": digest(canonical_json(hashes)),
            "sourceFileCount": len(hashes),
            "sourceSymlinks": sorted(source_links),
            "lockfileSha256": digest(source["uv.lock"]),
            "codexArchive": PAYLOAD_FILE.name,
            "codexArchiveSha256": digest(payload_archive),
            "codexTreeSha256": digest(canonical_json(payload_hashes)),
            "codexFileCount": len(payload_hashes),
            "skillCount": len(skills),
            "modules": list(MODULES),
            "normalization": "workflowkit-bmad-codex/v3",
            "dependencyWheels": wheel_provenance,
            "license": "MIT",
        }
        atomic_write(METADATA_FILE, (json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        print(json.dumps({"ok": True, "sourceFiles": len(hashes), "sourceSha256": digest(source_archive),
                          "codexFiles": len(payload_hashes), "codexSha256": digest(payload_archive),
                          "skills": len(skills)}))
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile, tarfile.TarError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())

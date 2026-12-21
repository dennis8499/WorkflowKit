#!/usr/bin/env python3
"""Run WorkflowKit Skill helpers with temp and package caches in a writable root."""
from __future__ import annotations

import os
from pathlib import Path
import contextlib
import stat
import subprocess
import sys
import uuid
import hashlib
import importlib.util
import json


class RuntimePathError(OSError):
    """The selected WorkflowKit runtime is not safe and writable."""


def _split_arguments(argv: list[str]) -> tuple[Path | None, list[str]]:
    try:
        separator = argv.index("--")
    except ValueError as error:
        raise ValueError("Usage: run.py [--runtime-root PATH] -- COMMAND [ARG ...]") from error
    options, command = argv[:separator], argv[separator + 1 :]
    if not command:
        raise ValueError("A command must follow `--`.")
    runtime = None
    index = 0
    while index < len(options):
        option = options[index]
        if option == "--runtime-root" and index + 1 < len(options):
            if runtime is not None:
                raise ValueError("Specify --runtime-root only once.")
            if not options[index + 1].strip():
                raise ValueError("--runtime-root must name a writable directory.")
            runtime = Path(options[index + 1])
            index += 2
        elif option.startswith("--runtime-root="):
            if runtime is not None:
                raise ValueError("Specify --runtime-root only once.")
            value = option.partition("=")[2]
            if not value.strip():
                raise ValueError("--runtime-root must name a writable directory.")
            runtime = Path(value)
            index += 1
        else:
            raise ValueError(f"Unknown runner option: {option}")
    return runtime, command


def _is_reparse_point(path: Path) -> bool:
    try:
        information = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(information.st_mode):
        return True
    attributes = getattr(information, "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _check_plain_parents(path: Path) -> None:
    probe = path
    while probe != probe.parent:
        if _is_reparse_point(probe):
            raise RuntimePathError(f"runtime path contains a symlink or junction: {probe}")
        probe = probe.parent


def _check_writable_directory(path: Path) -> Path:
    _check_plain_parents(path)
    path.mkdir(parents=True, exist_ok=True)
    _check_plain_parents(path)
    if not path.is_dir():
        raise RuntimePathError(f"runtime path is not a directory: {path}")
    resolved = path.resolve(strict=True)
    if not os.path.samefile(path, resolved):
        raise RuntimePathError(f"runtime path does not resolve to itself: {path}")
    source = path / f".workflow-kit-probe-{uuid.uuid4().hex}"
    destination = path / f".workflow-kit-probe-{uuid.uuid4().hex}"
    try:
        with source.open("xb") as stream:
            stream.write(b"WorkflowKit writable runtime probe\n")
        os.replace(source, destination)
        if destination.read_bytes() != b"WorkflowKit writable runtime probe\n":
            raise RuntimePathError(f"runtime write probe did not preserve its contents: {path}")
    finally:
        with contextlib.suppress(OSError):
            source.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            destination.unlink(missing_ok=True)
    return resolved


def _session_runtime(command: list[str]) -> Path | None:
    """Give Reviewer caches a stable sibling that never enters their owned runtime."""
    script_index = next(
        (index for index, argument in enumerate(command)
         if Path(argument).name.casefold() == "review_session.py"),
        None,
    )
    if script_index is None:
        return None
    for index, argument in enumerate(command[script_index + 1 :], script_index + 1):
        if argument == "--runtime-root" and index + 1 < len(command):
            session_root = Path(command[index + 1]).expanduser()
            return session_root.with_name(session_root.name + "-workflow-kit")
        if argument.startswith("--runtime-root="):
            session_root = Path(argument.partition("=")[2]).expanduser()
            return session_root.with_name(session_root.name + "-workflow-kit")
    return None


def runtime_paths(install_root: Path, requested: Path | None, command: list[str]) -> tuple[Path, Path]:
    if requested is not None:
        root = requested.expanduser()
    else:
        root = _session_runtime(command) or install_root / ".gitlab-workspace" / "runtime"
    if not root.is_absolute():
        root = Path.cwd() / root
    root = Path(os.path.abspath(root))
    checked = []
    for directory in (root, root / "tmp", root / "uv-cache"):
        try:
            checked.append(_check_writable_directory(directory))
        except PermissionError as error:
            denied = Path(error.filename) if error.filename else directory
            if denied.parent == directory and denied.name.startswith(".workflow-kit-probe-"):
                denied = directory
            raise PermissionError(error.errno, error.strerror, str(denied),
                                  getattr(error, "winerror", None)) from error
    _, temporary, cache = checked
    return temporary, cache


def child_environment(temporary: Path, cache: Path, command: list[str]) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        TEMP=str(temporary),
        TMP=str(temporary),
        TMPDIR=str(temporary),
        UV_CACHE_DIR=str(cache),
        PYTHONDONTWRITEBYTECODE="1",
    )
    if Path(command[0]).name.casefold() in {"uv", "uv.exe"}:
        environment.update(
            UV_NO_PROJECT="1",
            UV_PYTHON=sys.executable,
            UV_PYTHON_DOWNLOADS="never",
        )
    return environment


def _installed_bmad_wheels(install_root: Path, wheelhouse: Path) -> list[str]:
    marker = install_root / ".gitlab-workspace" / "tool-manifests" / "workflow-kit.json"
    _check_plain_parents(marker)
    with marker.open("rb") as stream:
        raw = stream.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("WorkflowKit install manifest is too large.")
    install = json.loads(raw)
    files = install.get("files") if isinstance(install, dict) else None
    if not isinstance(files, dict):
        raise ValueError("WorkflowKit install manifest is missing its file inventory.")
    directory = wheelhouse.relative_to(install_root)
    wheels = []
    for filename, expected in sorted(files.items()):
        relative = Path(filename)
        if relative.parent != directory or not relative.name.endswith("-py3-none-any.whl"):
            continue
        wheel = wheelhouse / relative.name
        _check_plain_parents(wheel)
        with wheel.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Bundled BMAD dependency differs from the installed manifest: {wheel.name}")
        wheels.append(str(wheel))
    if not wheels:
        raise ValueError("WorkflowKit install manifest is missing the bundled BMAD wheels.")
    return wheels


def bundled_bmad_command(install_root: Path, command: list[str], temporary: Path) -> tuple[list[str], dict[str, str]]:
    """Resolve bundled BMAD script dependencies from the installed wheelhouse."""
    if Path(command[0]).name.casefold() not in {"uv", "uv.exe"} or command[1:2] != ["run"]:
        return command, {}
    script_index = next((index for index, argument in enumerate(command[2:], 2) if argument.casefold().endswith(".py")), None)
    wheelhouse = install_root / "_bmad" / "_workflowkit_wheels"
    if script_index is None or not wheelhouse.is_dir():
        return command, {}
    script = Path(command[script_index]).resolve()
    skill_root = install_root / ".agents" / "skills"
    in_bmad_skill = script.is_relative_to(skill_root) and (
        (name := script.relative_to(skill_root).parts[0]) == "bmad" or name.startswith(("bmad-", "bmod-"))
    )
    if not script.is_relative_to(install_root / "_bmad") and not in_bmad_skill:
        return command, {}
    _check_plain_parents(wheelhouse)
    environment = {"PYTHONUTF8": "1"}
    # uv nests script environments several directories below TEMP. Include a
    # representative installed wheel file in the MAX_PATH check; checking only
    # TEMP misses paths that are short enough here but too long for uv's venv.
    uv_environment_suffix = (r"\.tmp123456\environments-v2\render-skill-" + "0" * 32
                             + r"\Lib\site-packages\jinja2\environment.py")
    temporary_length = len(str(temporary).encode("utf-16-le", errors="surrogatepass")) // 2
    if os.name == "nt" and temporary_length + len(uv_environment_suffix) >= 248:
        if any(option not in {"--no-cache", "--no-cache-dir", "-n"} for option in command[2:script_index]):
            raise ValueError("Use a short --runtime-root to run BMAD with additional uv options on Windows.")
        # uv can hang while creating script environments beneath a deep Windows TEMP.
        # These verified pure Python wheels can be imported without an environment.
        directories = [str(script.parent), *_installed_bmad_wheels(install_root, wheelhouse), os.environ.get("PYTHONPATH", "")]
        environment["PYTHONPATH"] = os.pathsep.join(filter(None, directories))
        return [sys.executable, "-S", "-B", str(script), *command[script_index + 1:]], environment
    if os.name == "nt" and str(script).startswith("\\\\?\\"):
        # CPython may omit an extended-length script directory from sys.path.
        directories = [str(script.parent), os.environ.get("PYTHONPATH", "")]
        environment["PYTHONPATH"] = os.pathsep.join(filter(None, directories))
    offline = [*command[:2], "--offline", "--no-index", "--no-build", "--find-links", str(wheelhouse), *command[2:]]
    return offline, environment


def _review_launcher(arguments: list[str], *, request: bool, manifest_sha: str | None = None):
    """Authenticate the sibling module before importing any of its code."""
    runner = Path(__file__).resolve()
    module_path = runner.with_name("review_launch.py")
    _check_plain_parents(module_path)
    if not module_path.is_file():
        raise ValueError("WorkflowKit review launcher is missing; check the installation.")
    marker = None
    if request:
        def option(name):
            if arguments.count(name) != 1 or arguments.index(name) + 1 >= len(arguments):
                raise ValueError(f"Specify {name} exactly once.")
            return arguments[arguments.index(name) + 1]
        source = Path(option("--review-request"))
        _check_plain_parents(source)
        expected_request = option("--expected-request-sha256")
        if not source.is_absolute() or not source.is_file() or source.stat().st_size > 256 * 1024:
            raise ValueError("Review launch request must be a bounded absolute ordinary file.")
        with source.open("rb") as stream:
            raw = stream.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError("Review launch metadata exceeds the size limit.")
        if hashlib.sha256(raw).hexdigest() != expected_request:
            raise ValueError("Review launch request SHA-256 differs; use the original request file.")
        binding = json.loads(raw.decode("utf-8-sig"))["binding"]["workflow_kit_runner"]
        if not isinstance(binding, dict):
            raise ValueError("Review launch requires an installed runner binding object.")
        if binding.get("script_sha256") != hashlib.sha256(runner.read_bytes()).hexdigest():
            raise ValueError("WorkflowKit runner differs from the bound request.")
        expected = binding.get("review_launch_sha256")
    else:
        root = runner.parent.parent.parent
        marker_path = root / ".gitlab-workspace" / "tool-manifests" / "workflow-kit.json"
        _check_plain_parents(marker_path)
        if not marker_path.is_file():
            raise ValueError("Read-only runner requires a verified installation manifest.")
        limit = 16 * 1024 * 1024
        with marker_path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit or manifest_sha is not None and hashlib.sha256(raw).hexdigest() != manifest_sha:
            raise ValueError("WorkflowKit installation manifest differs from the verified status.")
        marker = json.loads(raw.decode("utf-8"))
        files = marker.get("files") if isinstance(marker, dict) else None
        if not isinstance(files, dict):
            raise ValueError("Installed manifest requires a managed file map.")
        if files.get(".agents/gitlab-workspace-kit/run.py") != hashlib.sha256(runner.read_bytes()).hexdigest():
            raise ValueError("WorkflowKit runner differs from its installed manifest.")
        expected = files.get(".agents/gitlab-workspace-kit/review_launch.py")
    module_bytes = module_path.read_bytes()
    if expected != hashlib.sha256(module_bytes).hexdigest():
        raise ValueError("WorkflowKit review launcher changed; recreate the launch request.")
    spec = importlib.util.spec_from_file_location("workflowkit_review_launch", module_path)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    exec(compile(module_bytes, str(module_path), "exec"), module.__dict__)
    return module, runner, marker


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    options = arguments[:arguments.index("--")] if "--" in arguments else arguments
    if "--review-request" in options or arguments[:1] == ["--read-only"]:
        try:
            if "--review-request" in options:
                module, runner, _ = _review_launcher(arguments, request=True)
                return module.launch(arguments, runner, runtime_paths, child_environment)
            inspection = arguments[1:]
            manifest_sha = None
            if inspection[:1] == ["--expected-install-manifest-sha256"]:
                if len(inspection) < 2:
                    raise ValueError("An installation manifest SHA-256 is required.")
                manifest_sha, inspection = inspection[1], inspection[2:]
            requested, command = _split_arguments(inspection)
            if requested is not None:
                raise ValueError("Read-only inspection does not accept a scratch runtime override.")
            module, runner, marker = _review_launcher(arguments, request=False, manifest_sha=manifest_sha)
            command = module.trusted_readonly(command, runner, marker)
            return subprocess.run(command, env=module.readonly_environment(), check=False).returncode
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
            sys.stderr.write(json.dumps({"schema": "ReviewLaunchError/v1", "code": "launch.invalid-request",
                                         "error": str(error)}, ensure_ascii=False) + "\n")
            return 2
    try:
        requested, command = _split_arguments(arguments)
        # run.py is installed under <workspace>/.agents/gitlab-workspace-kit/.
        install_root = Path(__file__).resolve().parents[2]
        temporary, cache = runtime_paths(install_root, requested, command)
        command, bmad_environment = bundled_bmad_command(install_root, command, temporary)
    except (OSError, ValueError) as error:
        detail = str(error)
        if isinstance(error, OSError) and getattr(error, "winerror", None) == 5:
            detail = f"access denied (WinError 5): {detail}"
        sys.stderr.write(
            "WorkflowKit runner could not prepare a writable runtime. "
            f"{detail}. Choose a writable --runtime-root and invoke the command again.\n"
        )
        return 2
    try:
        environment = child_environment(temporary, cache, command)
        environment.update(bmad_environment)
        return subprocess.run(command, env=environment, check=False).returncode
    except OSError as error:
        sys.stderr.write(f"WorkflowKit runner could not launch child command {command[0]!r}: {error}\n")
        return 127 if isinstance(error, FileNotFoundError) else 126


if __name__ == "__main__":
    raise SystemExit(main())

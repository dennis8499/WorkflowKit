#!/usr/bin/env python3
"""Prepare and run BA verification for an active workbench task."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory


KIT = ".agents/gitlab-workspace-kit"
WIKI = ".agents/skills/codebase-wiki"
BA_SCRIPTS = f"{KIT}/scripts"
LOCKFILE = "ba-verification-windows-amd64.txt"
ENGINES = "ba_verification_engines.py"
SAVE = "ba_verification_save.py"
EXECUTION_FILES = (f"{BA_SCRIPTS}/{LOCKFILE}", f"{BA_SCRIPTS}/{ENGINES}", f"{BA_SCRIPTS}/{SAVE}",
                   *(f"{WIKI}/scripts/{name}.py" for name in (
                       "verify-ba", "ba_verification", "bounded_process", "wiki_transaction", "frontmatter",
                       "check-stale", "offline_git", "rebuild-index", "validate-frontmatter")))
LOCKED_FILES = (f"{KIT}/run.py", f"{BA_SCRIPTS}/ba-verification.py", f"{KIT}/runner-capabilities.json",
                f"{WIKI}/capabilities.json", *EXECUTION_FILES)
RESULT = "workflowkit-ba-verification/v1"
ENVIRONMENT_SCHEMA = "workflowkit-ba-environment/v1"
ENVIRONMENT_NAME = r"kit-[a-f0-9]{32}"


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _plain(path: Path, *, directory=False):
    if path.resolve(strict=True) != path or (path.is_dir() if directory else path.is_file()) is False:
        raise ValueError("BA task path must be an ordinary path inside the installed workspace")
    for entry in (path, *path.parents):
        if entry.is_symlink() or getattr(entry.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("BA task paths cannot contain junctions or symlinks")
    return path


def _read(path, maximum=4 * 1024 * 1024):
    with _plain(path).open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("managed BA asset exceeded its read limit")
    return data


def _installed(root, manifest_sha):
    raw = _read(root / ".gitlab-workspace/tool-manifests/workflow-kit.json", maximum=16 * 1024 * 1024)
    if _digest(raw) != manifest_sha:
        raise ValueError("WorkflowKit installation changed after the workbench authorized this task")
    marker = json.loads(raw)
    if "ba-verification" not in marker["capabilities"]:
        raise ValueError("installed profile does not declare BA verification")
    verified = {}
    for relative in LOCKED_FILES:
        data = _read(root / relative)
        if _digest(data) != marker["files"].get(relative):
            raise ValueError(f"managed BA asset changed: {relative}")
        verified[relative] = data
    capabilities = json.loads(verified[f"{KIT}/runner-capabilities.json"])
    wiki = json.loads(verified[f"{WIKI}/capabilities.json"])
    contract = wiki.get("intents", {}).get("ba_verification", {})
    if capabilities.get("ba_verification") != 1 or contract.get("model_schema") != "codebase-wiki-ba-model/v1":
        raise ValueError("BA verifier contract is incompatible with this WorkflowKit")
    return {Path(relative).name: verified[relative] for relative in EXECUTION_FILES}, marker.get("baRuntime")


def _identity(lockfile):
    fingerprint = [str(Path(sys.executable).resolve()), sys.version, sysconfig.get_config_var("SOABI"),
                   platform.system(), platform.machine(), _digest(_read(lockfile))]
    return _digest(json.dumps(fingerprint).encode("utf-8"))


def _check_cancelled(cancelled):
    if cancelled():
        raise ValueError("BA task was cancelled")


def _extended_path(path):
    text = str(path)
    if sys.platform != "win32" or text.startswith("\\\\?\\"):
        return path
    return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)


def _python(environment):
    # Launching the venv with this spelling keeps sys.prefix long-path aware.
    return _extended_path(_plain(environment / "Scripts/python.exe"))


def _environment_digest(environment, cancelled):
    environment = _extended_path(environment)
    digest = hashlib.sha256()
    size, count = 0, 0

    def fail(error):
        raise error

    for directory, folders, files in os.walk(environment, onerror=fail):
        folders.sort()
        for name in (*folders, *sorted(files)):
            _check_cancelled(cancelled)
            path = Path(directory) / name
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("BA venv contains a redirected entry")
            relative = path.relative_to(environment).as_posix()
            digest.update(relative.encode("utf-8") + b"\0")
            count += 1
            if count > 20_000:
                raise ValueError("BA venv contains too many files")
            if stat.S_ISDIR(info.st_mode):
                digest.update(b"directory\n")
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("BA venv contains a special file")
            file_digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    size += len(chunk)
                    if size > 384 * 1024 * 1024:
                        raise ValueError("BA venv exceeded its integrity check limit")
                    file_digest.update(chunk)
            digest.update(file_digest.hexdigest().encode("ascii") + b"\n")
    return digest.hexdigest()


def _signature(environment, authorization, identity, fingerprint):
    material = json.dumps([ENVIRONMENT_SCHEMA, str(environment), identity, fingerprint]).encode("utf-8")
    return hmac.new(authorization, material, hashlib.sha256).hexdigest()


def _ready(runtime, identity, authorization, cancelled, receipt, expected=None):
    if not isinstance(receipt, dict):
        raise ValueError("請在工作台重新安裝 WorkflowKit 以準備 BA 工具環境。")
    name = receipt.get("environment")
    if not isinstance(name, str) or not re.fullmatch(ENVIRONMENT_NAME, name):
        raise ValueError("BA venv readiness record has an invalid path")
    if expected is not None and name != expected:
        raise ValueError("BA venv changed after this task was prepared")
    environment = runtime / ".venv" / name
    fingerprint, signature = receipt.get("sha256"), receipt.get("signature")
    if (receipt.get("schema") != ENVIRONMENT_SCHEMA or receipt.get("identity") != identity
            or not isinstance(fingerprint, str) or not re.fullmatch(r"[a-f0-9]{64}", fingerprint)
            or not isinstance(signature, str) or not re.fullmatch(r"[a-f0-9]{64}", signature)
            or not hmac.compare_digest(signature, _signature(environment, authorization, identity, fingerprint))):
        raise ValueError("BA venv does not have a matching workbench integrity receipt")
    if _environment_digest(_plain(environment, directory=True), cancelled) != fingerprint:
        raise ValueError("BA venv files changed after installation")
    return environment


def _run_json(run, python, args, *, cwd, cancelled, timeout=30):
    result = run([str(python), "-X", "utf8", "-I", "-B", *map(str, args)], cwd=cwd, cancelled=cancelled,
                 timeout=timeout, text=True, max_output_bytes=16 * 1024 * 1024)
    if result.returncode:
        lines = result.stderr.splitlines() or result.stdout.splitlines()
        raise ValueError(lines[-1][:400] if lines else f"BA helper exited {result.returncode}")
    return json.loads(result.stdout)


def _pip_command(python):
    try:
        import ensurepip
    except ImportError as error:
        raise ValueError("the selected CPython must include its bundled pip wheel") from error

    # Python 3.11's default venv also seeds setuptools, whose bundled test files
    # can exceed Windows path limits. Run only CPython's bundled pip wheel.
    wheels = list(Path(ensurepip.__file__).resolve().with_name("_bundled").glob("pip-*.whl"))
    if len(wheels) != 1:
        raise ValueError("the selected CPython must include its bundled pip wheel")
    boot = ("import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); "
            "runpy.run_module('pip', run_name='__main__', alter_sys=True)")
    return [str(python), "-X", "utf8", "-I", "-B", "-c", boot, str(_plain(wheels[0])),
            "--isolated", "--disable-pip-version-check"]


def check_platform():
    if not (sys.platform == "win32" and platform.python_implementation() == "CPython"
            and platform.machine().upper() == "AMD64" and sys.version_info[:2] in {(3, 11), (3, 14)}):
        raise ValueError("BA tool wheels support Windows x64 CPython 3.11 and 3.14")


def check_environment(assets, runtime, job, run, cancelled, authorization, receipt):
    environment = _ready(runtime, _identity(assets / LOCKFILE), authorization, cancelled, receipt)
    health = _run_json(run, _python(environment), [assets / ENGINES, "health"], cwd=job, cancelled=cancelled)
    return {"status": "ready", "environment": environment.name, "reused": True, **health}


def build_environment(assets, runtime, environment, run, cancelled, authorization):
    """Fill the installer-owned final directory and return its signed receipt."""
    creation = run([sys.executable, "-I", "-B", "-m", "venv", "--without-pip", str(_extended_path(environment))], cwd=assets,
                   cancelled=cancelled, timeout=45, text=True)
    if creation.returncode:
        message = " ".join((creation.stderr or creation.stdout).splitlines())[:320]
        raise ValueError(f"Python venv could not be created: {message}")
    python = _python(environment)
    pip = _pip_command(python)
    install = [*pip, "--no-cache-dir", "install", "--require-hashes", "--only-binary=:all:", "--retries", "1",
               "--timeout", "12", "-r", str(assets / LOCKFILE)]
    wheelhouse = runtime / "wheelhouse"
    if os.path.lexists(wheelhouse):
        install += ["--no-index", "--find-links", str(_plain(wheelhouse, directory=True))]
    else:
        install += ["--index-url", "https://pypi.org/simple"]
    result = run(install, cwd=assets, timeout=150, text=True, cancelled=cancelled,
                 env={**os.environ, "PIP_CONFIG_FILE": os.devnull})
    if result.returncode:
        errors = [row for row in result.stderr.splitlines() if row.startswith("ERROR")]
        raise ValueError(errors[0][:300] if errors else "locked BA wheel installation failed")
    run([*pip, "check"], cwd=assets, timeout=20, cancelled=cancelled, check=True)
    health = _run_json(run, python, [assets / ENGINES, "health"], cwd=assets, cancelled=cancelled)
    fingerprint = _environment_digest(environment, cancelled)
    identity = _identity(assets / LOCKFILE)
    _check_cancelled(cancelled)
    receipt = {"schema": ENVIRONMENT_SCHEMA, "environment": environment.name, "identity": identity,
               "sha256": fingerprint, "signature": _signature(environment, authorization, identity, fingerprint)}
    return receipt, {"status": "ready", "environment": environment.name, "reused": False, **health}


def _verify(assets, runtime, job, run, cancelled, authorization, ba_runtime, environment, document_sha):
    model = job / "model.json"
    sha = _digest(_read(model, 1024 * 1024))
    base = _run_json(run, sys.executable, [assets / "verify-ba.py", "--model", model],
                     cwd=job, cancelled=cancelled, timeout=32)
    if base.get("model_sha256") != sha or base.get("document_sha256") != document_sha:
        raise ValueError("BA model or document SHA-256 differs from the workbench task")
    enhanced = {}
    try:
        ready = (_ready(runtime, _identity(assets / LOCKFILE), authorization, cancelled, ba_runtime, expected=environment)
                 if environment else None)
        python = _python(ready) if ready else None
    except (OSError, ValueError) as error:
        python = None
        reason = str(error)
    else:
        reason = "BA tool environment is unavailable"
    for engine in ("z3", "hypothesis", "crosshair"):
        _check_cancelled(cancelled)
        if python is None:
            enhanced[engine] = {"status": "unverified", "reason": reason}
            continue
        progress = assets / f"{engine}-progress.json"
        try:
            receipt = _run_json(run, python, [assets / ENGINES, engine, "--core", assets,
                                             "--model", model, "--progress", progress], cwd=job, cancelled=cancelled)
            if receipt.get("model_sha256") != sha:
                raise ValueError("tool used a different model snapshot")
            enhanced[engine] = receipt
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            receipt = {"status": "unverified"}
            if progress.exists():
                try:
                    prior = json.loads(_read(progress, 16 * 1024 * 1024))
                    if prior.get("model_sha256") == sha and prior.get("targets", 0) > 0:
                        receipt = prior
                except (OSError, ValueError):
                    pass
            enhanced[engine] = {**receipt, "reason": str(error)}
    _check_cancelled(cancelled)
    return {"status": "complete" if base["status"] == "complete" and all(
                row["status"] in ("complete", "searched") for row in enhanced.values()) else "partial",
            "model_sha256": sha, "document_sha256": document_sha, "baseline": base, "engines": enhanced}


def _execute(args, root, runtime, job, assets, cancelled, authorization, ba_runtime):
    from bounded_process import run_bounded
    if args.command == "snapshot":
        from wiki_transaction import snapshot
        with (job / "wiki-snapshot.json").open("x", encoding="utf-8") as stream:
            json.dump(snapshot(root), stream)
        return {"status": "captured"}
    if args.command == "prepare":
        return check_environment(assets, runtime, job, run_bounded, cancelled, authorization, ba_runtime)
    if args.command == "run":
        value = _verify(assets, runtime, job, run_bounded, cancelled, authorization, ba_runtime, args.environment,
                        args.document_sha256)
        with (job / "verified.json").open("x", encoding="utf-8") as stream:
            json.dump({"document_sha256": value["document_sha256"], "model_sha256": value["model_sha256"]}, stream)
        return value
    if args.document is None or args.source_root is None:
        raise ValueError("save requires document and source bindings")
    from ba_verification_save import save_report
    value = save_report(root, job, _plain(args.document), args.document_sha256,
                        _plain(args.source_root, directory=True), args.report, cancelled, scripts=assets)
    temporary = job / "saved.tmp"
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream)
    os.replace(temporary, job / "saved.json")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("snapshot", "prepare", "run", "save"))
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--document-sha256")
    parser.add_argument("--document", type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--report")
    parser.add_argument("--environment")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    try:
        authorization = bytes.fromhex(os.environ.pop("GITLAB_WORKSPACE_BA_AUTH", ""))
        if len(authorization) != 32:
            raise ValueError("BA helper requires the workbench runtime authorization")
        if not re.fullmatch(r"[a-f0-9]{32}", args.request_id):
            raise ValueError("invalid BA request ID")
        verified, ba_runtime = _installed(root, args.manifest_sha256)
        runtime = _plain(root / ".gitlab-workspace/runtime/ba-verification", directory=True)
        job = _plain(runtime / "jobs" / args.request_id / "host", directory=True)
        def cancelled():
            return (job / "cancel").exists()
        _check_cancelled(cancelled)
        # Only the verified bytes enter the private import directory.
        with TemporaryDirectory(prefix="tools-", dir=job) as directory:
            assets = Path(directory)
            for name, data in verified.items():
                (assets / name).write_bytes(data)
            sys.path.insert(0, str(assets))
            try:
                value = _execute(args, root, runtime, job, assets, cancelled, authorization, ba_runtime)
            finally:
                sys.path.pop(0)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        value = {"status": "unverified", "reason": str(error)}
    print(json.dumps({"schema": RESULT, "request_id": args.request_id, **value}, separators=(",", ":")))


if __name__ == "__main__":
    main()

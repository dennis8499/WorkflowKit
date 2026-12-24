"""Validate an installed Reviewer binding and launch its fixed request as argv."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time


SHA = re.compile(r"[a-f0-9]{64}")
ACTIONS = ("start", "status", "view", "check", "finish", "cancel", "preflight", "schema")
TOOLS = {"merge-reviewer": "compact", "release-reviewer": "v3", "security-reviewer": "security-v1"}
RELEASE_CAPABILITY_MANIFEST = "release-capabilities.json"
ADVANCED = {"security-reviewer": {"security": "security_scope", "previous_request_id": "review_history"},
            "merge-reviewer": {"compare_with": "compare_with"},
            "release-reviewer": {"previous_request_id": "review_history", "workspace_context": "rollout_review",
                                 "no_fsmonitor": "fsmonitor_control"}}
RELEASE_CURSORS = {"--outcome-cursor": "published_outcome_paging",
                   "--network-log-cursor": "published_network_log_paging"}
VIEW_OPTIONS = {"--artifact", "--artifact-scope", "--pointer", "--offset", "--page-size",
                "--string-offset", "--requests-file"}
SKIP = {"__pycache__", ".pytest_cache", ".git"}


def plain(value: str | Path, *, file: bool = False) -> Path:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError("Review launch paths must be non-empty path strings.")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Review launch paths must be absolute.")
    path = Path(os.path.abspath(path))
    for parent in (path, *path.parents):
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Review launch paths must not contain links or junctions.")
    if file and not path.is_file():
        raise ValueError(f"Expected an installed ordinary file: {path}")
    return path


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_object(path: Path, *, maximum: int = 256 * 1024) -> dict:
    path = plain(path, file=True)
    if path.stat().st_size > maximum:
        raise ValueError("Review launch metadata exceeds the size limit.")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Expected a review launch JSON object.")
    return value


def payload(directory: Path) -> list[list[str]]:
    rows = []
    for root, dirs, names in os.walk(directory, followlinks=False):
        dirs[:] = [name for name in dirs if name not in SKIP]
        for name in dirs:
            plain(Path(root) / name)
        for name in names:
            if name.endswith(".pyc") or name in SKIP:
                continue
            path = plain(Path(root) / name, file=True)
            rows.append([path.relative_to(directory).as_posix(), sha(path.read_bytes())])
    rows.sort(key=lambda row: row[0].encode("utf-8"))
    return rows


def verify_managed_directory(directory: Path, install_root: Path, files: dict) -> None:
    prefix = directory.relative_to(install_root).as_posix() + "/"
    actual = {prefix + name: digest for name, digest in payload(directory)}
    expected = {name: digest for name, digest in files.items() if name.startswith(prefix)}
    if actual != expected:
        raise ValueError("Installed helper payload differs from the managed manifest.")


def verify_binding(binding: dict, runner: Path) -> tuple[Path, str | None]:
    if not isinstance(binding, dict) or binding.get("schema") != "InstalledReviewerBinding/v1" or binding.get("tool") not in tuple(TOOLS):
        raise ValueError("Review launch needs an installed Reviewer binding.")
    tool = binding["tool"]
    script = plain(binding.get("script_path", ""), file=True)
    directory = script.parent.parent
    if script.name != "review_session.py" or script.parent.name != "scripts" or directory.name != tool:
        raise ValueError("Reviewer entrypoint does not match the bound tool.")
    install_root = runner.parent.parent.parent
    if directory != install_root / ".agents" / "skills" / tool:
        raise ValueError("Reviewer and runner must belong to the same installation.")
    skill = plain(directory / "SKILL.md", file=True)
    version = plain(directory / "VERSION", file=True).read_text(encoding="utf-8").strip()
    if version != binding.get("version"):
        raise ValueError("Installed Reviewer version changed; recreate the launch request.")
    rows = payload(directory)
    actual = {"script_sha256": sha(script.read_bytes()), "skill_sha256": sha(skill.read_bytes()),
              "payload_sha256": sha(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
              "payload_files": len(rows)}
    if any(binding.get(key) != value for key, value in actual.items()):
        raise ValueError("Installed Reviewer payload changed; recreate the launch request.")
    wrapper = binding.get("workflow_kit_runner", {})
    if (not isinstance(wrapper, dict) or plain(wrapper.get("script_path", ""), file=True) != runner
            or wrapper.get("script_sha256") != sha(runner.read_bytes())
            or wrapper.get("review_launch_sha256") != sha(plain(Path(__file__).absolute(), file=True).read_bytes())
            or wrapper.get("review_launch_request") != 1 or wrapper.get("read_only_inspection") is not True):
        raise ValueError("WorkflowKit runner binding changed or lacks review launch support.")
    if tool == "security-reviewer" and wrapper.get("security_review_launch") != 1:
        raise ValueError("Security Reviewer needs a compatible bound runner.")
    if tool == "release-reviewer":
        supported = wrapper.get("review_launch_tools")
        if not isinstance(supported, list) or tool not in supported:
            raise ValueError("WorkflowKit runner binding lacks Release Reviewer launch support.")
    release_manifest_sha = dict(rows).get(RELEASE_CAPABILITY_MANIFEST) if tool == "release-reviewer" else None
    return script, release_manifest_sha


def validate_rollout(context: dict, project: str) -> None:
    if not isinstance(context, dict) or set(context) != {"repositories"}:
        raise ValueError("Rollout requires repositories.")
    rows = context["repositories"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Select at least one supporting Repo.")
    seen = {plain(project)}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"path", "rollout"}:
            raise ValueError("Expected a supporting Repo path and rollout.")
        peer = plain(row["path"])
        if peer in seen:
            raise ValueError("Each supporting Repo must be distinct from the entry and other peers.")
        seen.add(peer)
        plan = row["rollout"]
        if (not isinstance(plan, dict) or set(plan) - {"current", "planned", "deploy_first", "rollback_first"}
                or plan.get("deploy_first", "either") not in ("entry", "peer", "either")
                or plan.get("rollback_first", "either") not in ("entry", "peer", "either", "none")):
            raise ValueError("Invalid deployment or rollback order.")
        for key in ("current", "planned"):
            ref = plan.get(key, "HEAD")
            if (not isinstance(ref, str) or not ref or ref.startswith("-") or re.search(r"[\s\x00-\x1f]", ref)
                    or ref.startswith("refs/") and not ref.startswith(("refs/heads/", "refs/remotes/"))):
                raise ValueError("Invalid rollout revision.")


def security_arguments(request: dict) -> list[str]:
    scope = request.get("security")
    if not isinstance(scope, dict) or set(scope) - {
            "mode", "deep", "path", "commit", "evidence", "expected_base_sha", "expected_head_sha"}:
        raise ValueError("Invalid Security Reviewer scope.")
    mode = scope.get("mode")
    if mode not in ("diff", "snapshot", "commit") or ("commit" in scope) != (mode == "commit"):
        raise ValueError("Invalid Security Reviewer mode.")
    if not isinstance(scope.get("deep", False), bool):
        raise ValueError("Invalid deep review flag.")
    args = ["--deep"] if scope.get("deep") else []
    if ("expected_base_sha" in scope) != ("expected_head_sha" in scope):
        raise ValueError("Bind both MR revisions.")
    for name in ("commit", "path", "evidence", "expected_base_sha", "expected_head_sha"):
        if name not in scope:
            continue
        value = scope[name]
        if not isinstance(value, str) or not value or value.startswith("-") or re.search(r"[\0\r\n]", value):
            raise ValueError("Security Reviewer needs a non-empty literal argument.")
        if name in ("path", "evidence") and (Path(value).is_absolute() or ".." in value.replace("\\", "/").split("/")):
            raise ValueError("Security Reviewer paths must be project-relative.")
        if name.startswith("expected_") and (mode != "diff" or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value)):
            raise ValueError("Invalid MR revision.")
        args.extend(["--" + name.replace("_", "-"), value])
    return args


def advanced_arguments(request: dict, caps: dict) -> list[str]:
    if request["schema"] == "ReviewLaunchRequest/v1":
        return []
    options = ADVANCED[request["tool"]]
    require_features(caps, tuple(feature for key, feature in options.items() if key in request))
    args = security_arguments(request) if request["tool"] == "security-reviewer" else []
    for key in ("compare_with", "previous_request_id"):
        if key in request:
            args.extend(["--" + key.replace("_", "-"), request[key]])
    if "workspace_context" in request:
        args.extend(["--workspace-context-json", json.dumps(request["workspace_context"], ensure_ascii=False,
                                                            separators=(",", ":"))])
    if request.get("no_fsmonitor"):
        args.append("--no-fsmonitor")
    return args


def load_request(path: str, expected: str, runner: Path, *, timings: dict | None = None) -> tuple[dict, Path, str | None]:
    started = time.perf_counter()
    source = plain(path, file=True)
    with source.open("rb") as stream:
        raw = stream.read(256 * 1024 + 1)
    if not isinstance(expected, str) or not SHA.fullmatch(expected) or len(raw) > 256 * 1024 or sha(raw) != expected:
        raise ValueError("Review launch request SHA-256 differs; use the original request file.")
    value = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Expected a review launch JSON object.")
    allowed = {"schema", "tool", "request_id", "workspace", "project", "base", "head", "runtime_root",
               "workspace_file", "auth_scope", "binding", "draft_format", "refresh", "no_fetch"}
    tool = value.get("tool")
    if value.get("schema") not in ("ReviewLaunchRequest/v1", "ReviewLaunchRequest/v2") or not isinstance(tool, str) or tool not in TOOLS:
        raise ValueError("Unsupported review launch request schema or tool.")
    advanced = value["schema"] == "ReviewLaunchRequest/v2"
    if advanced:
        allowed.update(ADVANCED[tool])
    if set(value) - allowed:
        raise ValueError("Review launch request contains unsupported fields.")
    if not isinstance(value.get("request_id"), str) or not re.fullmatch(r"[a-f0-9]{32}", value["request_id"]):
        raise ValueError("Review launch request_id must be 32 lowercase hexadecimal characters.")
    for key in ("workspace", "project", "runtime_root"):
        if not isinstance(value.get(key), str):
            raise ValueError(f"Review launch requires {key}.")
        plain(value[key])
    scoped = tool == "security-reviewer"
    if scoped:
        security_arguments(value)
    for key in ("base", "head"):
        if scoped and value["security"]["mode"] != "diff" and value.get(key) == "":
            continue
        if scoped and value["security"]["mode"] != "diff":
            raise ValueError("Security snapshots and commits do not accept additional branches.")
        if not isinstance(value.get(key), str) or not value[key].strip() or "\0" in value[key]:
            raise ValueError(f"Review launch requires {key}.")
    if value.get("draft_format") != TOOLS[tool] or tool == "release-reviewer" and "no_fetch" in value:
        raise ValueError("Review launch options do not match the native Reviewer.")
    if "workspace_file" in value:
        plain(value["workspace_file"])
    if "auth_scope" in value and (not isinstance(value["auth_scope"], str) or not value["auth_scope"].strip()):
        raise ValueError("Review launch auth_scope must be non-empty text.")
    for key in ("refresh", "no_fetch", "no_fsmonitor"):
        if key in value and not isinstance(value[key], bool):
            raise ValueError(f"Review launch {key} must be boolean.")
    for key in ("compare_with", "previous_request_id"):
        if key in value and (not isinstance(value[key], str) or not re.fullmatch(r"[a-f0-9]{32}", value[key])
                             or value[key] == value["request_id"]):
            raise ValueError("Comparison requires another published request ID.")
    if "workspace_context" in value:
        validate_rollout(value["workspace_context"], value["project"])
    if timings is not None:
        timings["request_seconds"] = time.perf_counter() - started
    started = time.perf_counter()
    binding = value.get("binding")
    if not isinstance(binding, dict) or binding.get("tool") != tool:
        raise ValueError("Review launch tool must match its installed binding.")
    script, release_manifest_sha = verify_binding(binding, runner)
    if advanced and 2 not in binding["workflow_kit_runner"].get("review_launch_versions", []):
        raise ValueError("The bound runner lacks review launch v2 support.")
    if timings is not None:
        timings["binding_seconds"] = time.perf_counter() - started
    return value, script, release_manifest_sha


def readonly_environment() -> dict[str, str]:
    return {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def capabilities(command: list[str], tool: str = "merge-reviewer") -> dict:
    result = subprocess.run(command + ["capabilities"], env=readonly_environment(), capture_output=True,
                            text=True, encoding="utf-8", check=False, timeout=30)
    if result.returncode:
        raise ValueError("Installed Reviewer capabilities could not be read.")
    value = json.loads(result.stdout)
    schema = {"merge-reviewer": "MergeReviewCapabilities/v1", "release-reviewer": "ReviewCapabilities/v1",
              "security-reviewer": "SecurityReviewCapabilities/v1"}[tool]
    if (not isinstance(value, dict) or value.get("schema") != schema
            or tool != "merge-reviewer" and value.get("tool") != tool):
        raise ValueError("Installed Reviewer capabilities are not supported.")
    return value


def installed_capabilities(script: Path) -> dict | None:
    """Read only an already authenticated payload, never a mutable runtime cache."""
    path = script.parent.parent / "capabilities.json"
    if not path.exists():
        return None  # Historical installations keep their subprocess discovery.
    value = read_object(path)
    if (set(value) != {"schema", "protocol_version", "draft_formats", "features"}
            or value.get("schema") != "MergeReviewCapabilities/v1"
            or type(value.get("protocol_version")) is not int or value["protocol_version"] != 1
            or not isinstance(value.get("draft_formats"), list)
            or not all(isinstance(item, str) for item in value["draft_formats"])
            or not isinstance(value.get("features"), dict)
            or value["features"].get("capability_manifest") is not True):
        raise ValueError("Installed Reviewer capability manifest is invalid.")
    digest = hashlib.sha256()
    for helper in sorted(script.parent.glob("*.py"), key=lambda item: item.name):
        helper = plain(helper, file=True)
        digest.update(helper.name.encode("utf-8") + b"\0" + hashlib.sha256(helper.read_bytes()).digest())
    return {**value, "skill_version": plain(script.parent.parent / "VERSION", file=True).read_text(encoding="utf-8").strip(),
            "helper_sha256": digest.hexdigest(), "python_version": sys.version.split()[0],
            "python_executable": str(Path(sys.executable).resolve()),
            "capabilities_sha256": sha(path.read_bytes())}


def installed_release_capabilities(script: Path, expected_sha: str | None) -> dict | None:
    if expected_sha is None:
        return None
    path = plain(script.parent.parent / RELEASE_CAPABILITY_MANIFEST, file=True)
    limit = 256 * 1024
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Installed Release Reviewer capability manifest exceeds the size limit.")
    if sha(raw) != expected_sha:
        raise ValueError("Installed Release Reviewer capability manifest differs from the verified payload.")
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise ValueError("Installed Release Reviewer capability manifest is invalid.") from error
    if (not isinstance(value, dict)
            or set(value) != {"schema", "tool", "prepare_evidence", "updates_schema", "shared_cache_schema", "features"}
            or value["schema"] != "ReviewCapabilities/v1" or value["tool"] != "release-reviewer"
            or type(value["prepare_evidence"]) is not bool
            or value["updates_schema"] != "ReleaseReviewUpdates/v1" or value["shared_cache_schema"] != "ReviewerSharedCache/v2"
            or not isinstance(value["features"], dict)
            or any(type(flag) is not bool for flag in value["features"].values())):
        raise ValueError("Installed Release Reviewer capability manifest is invalid.")
    return value


def require_features(caps: dict, names: tuple[str, ...]) -> None:
    features = caps.get("features")
    if not isinstance(features, dict) or any(features.get(name) is not True for name in names):
        raise ValueError("Installed Reviewer lacks the required launch/inspection capabilities.")


def view_arguments(arguments: list[str]) -> list[str]:
    if len(arguments) % 2:
        if "--pointer" in arguments:
            raise ValueError("View is missing an option value. For the artifact root omit --pointer entirely. "
                             "PowerShell may discard an empty string argument.")
        raise ValueError("View accepts documented option/value pairs only.")
    seen = set()
    options = []
    for index in range(0, len(arguments), 2):
        key, value = arguments[index:index + 2]
        if key not in VIEW_OPTIONS or key in seen or "\0" in value:
            raise ValueError("View arguments cannot override launch identity or execution mode.")
        seen.add(key)
        if key != "--pointer" or value:
            options.extend((key, value))
    if ("--artifact" in seen) == ("--requests-file" in seen):
        raise ValueError("View needs exactly one artifact or requests-file.")
    return options


def schema_arguments(arguments: list[str]) -> list[str]:
    """Schema inspection has no session overrides or executable command input."""
    if arguments and (len(arguments) != 2 or arguments[0] != "--operation"
                      or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", arguments[1])):
        raise ValueError("Schema accepts only --operation with an operation identifier.")
    return arguments


def release_cursor(arguments: list[str], caps: dict) -> list[str]:
    """Only the native helper can validate the cursor against its saved receipt."""
    if (len(arguments) != 2 or arguments[0] not in RELEASE_CURSORS
            or not re.fullmatch(r"[0-9a-f]{64}\.[0-9]{1,16}", arguments[1])):
        raise ValueError("Release status accepts one publication cursor.")
    require_features(caps, (RELEASE_CURSORS[arguments[0]],))
    return arguments


def launch(argv: list[str], runner: Path, prepare_runtime, child_environment) -> int:
    started = time.perf_counter()
    timings = {}
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--review-request", required=True)
    parser.add_argument("--expected-request-sha256", required=True)
    parser.add_argument("--action", choices=ACTIONS, required=True)
    options, extra = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    args = parser.parse_args(options)
    request, script, release_manifest_sha = load_request(
        args.review_request, args.expected_request_sha256, runner, timings=timings)
    tool = request["tool"]
    merge = tool == "merge-reviewer"
    command = [sys.executable, "-X", "utf8", "-B", str(script)]
    phase_started = time.perf_counter()
    release = tool == "release-reviewer"
    caps = installed_capabilities(script) if merge else (
        installed_release_capabilities(script, release_manifest_sha) if release else None)
    capabilities_source = "verified-manifest" if caps is not None else "subprocess"
    if caps is None:
        caps = capabilities(command, tool) if not merge else capabilities(command)
    timings["capabilities_seconds"] = time.perf_counter() - phase_started
    require_features(caps, ("launch_preflight", "read_only_inspection"))
    if merge and "compact" not in caps.get("draft_formats", []):
        raise ValueError("Installed Reviewer does not support compact drafts.")
    if release and caps.get("prepare_evidence") is not True:
        raise ValueError("Installed Release Reviewer lacks prepared capture support.")
    advanced = advanced_arguments(request, caps)
    if extra and args.action == "status" and release:
        release_cursor(extra, caps)
    elif extra and args.action not in ("view", "schema"):
        raise ValueError("Only view or schema accepts documented inspection arguments; review identity is fixed.")
    if args.action == "schema":
        require_features(caps, ("operation_schema",))
        schema_arguments(extra)

    def completed(code):
        timings["total_seconds"] = time.perf_counter() - started
        print(json.dumps({"schema": "ReviewLaunchMetrics/v1", "action": args.action,
                          "returncode": code, "timings": timings,
                          "capabilities_source": capabilities_source}, separators=(",", ":")),
              file=sys.stderr, flush=True)
        return code
    identity = ["--runtime-root", request["runtime_root"], "--request-id", request["request_id"]]
    initial = identity + ["--workspace", request["workspace"], "--project", request["project"]]
    if request["base"]:
        initial.extend(["--base", request["base"], "--head", request["head"]])
    if merge:
        initial += ["--draft-format", request["draft_format"]]
    for key in ("workspace_file", "auth_scope"):
        if key in request:
            initial += ["--" + key.replace("_", "-"), request[key]]
    for key in ("refresh", "no_fetch"):
        if request.get(key):
            initial += ["--" + key.replace("_", "-")]
    initial.extend(advanced)
    job = plain(Path(request["runtime_root"]) / "jobs" / (request["request_id"] + ".json"))
    # Existing sessions validate their saved input digest in native start. Live
    # preflight must not turn a recoverable fixed snapshot into a fresh capture.
    if args.action == "start" and not job.exists():
        phase_started = time.perf_counter()
        inspected = subprocess.run(command + ["preflight"] + initial, env=readonly_environment(),
                                   capture_output=True, text=True, encoding="utf-8", check=False)
        timings["preflight_seconds"] = time.perf_counter() - phase_started
        if inspected.returncode:
            sys.stdout.write(inspected.stdout)
            sys.stderr.write(inspected.stderr)
            return completed(inspected.returncode)
        outcome = json.loads(inspected.stdout)
        expected_schema = {"merge-reviewer": "MergeReviewPreflight/v1", "release-reviewer": "ReleaseReviewPreflight/v1",
                           "security-reviewer": "SecurityReviewPreflight/v1"}[tool]
        if outcome.get("schema") != expected_schema or outcome.get("valid") is not True:
            raise ValueError("Native preflight did not validate the fixed launch inputs.")
    arguments = initial if args.action in ("start", "preflight") else identity
    if args.action == "start" and release:
        arguments += ["--prepare-evidence"]
    elif args.action == "status":
        arguments += ["--summary", *extra]
    elif args.action == "view":
        options = view_arguments(extra)
        if not merge and "--artifact-scope" in options[::2]:
            raise ValueError("Release Reviewer views use the request's owned evidence context.")
        arguments += (["--read-only"] if merge else []) + options
    elif args.action == "schema":
        arguments = schema_arguments(extra)
    command += [args.action] + arguments
    if args.action in ("status", "view", "preflight", "schema"):
        environment = readonly_environment()
    else:
        try:
            temporary, cache = prepare_runtime(runner.parent.parent.parent, None, command)
        except PermissionError as error:
            print(json.dumps({"schema": "ReviewLaunchError/v1", "code": "launch.runtime-not-writable",
                              "stage": "prepare_runtime", "action": args.action, "path": error.filename,
                              "terminal": False, "recoverable": True, "child_started": False,
                              "existing_job": job.exists(), "next_action": "retry-same-request",
                              "repair": "以有權寫入上述工作目錄的執行身分，重試相同輸入檔、摘要及動作。保留既有 request。",
                              "request_id": request["request_id"], "error": str(error)}, ensure_ascii=False),
                  file=sys.stderr, flush=True)
            return completed(2)
        environment = child_environment(temporary, cache, command)
    phase_started = time.perf_counter()
    result = subprocess.run(command, env=environment, check=False)
    timings["child_seconds"] = time.perf_counter() - phase_started
    return completed(result.returncode)


def trusted_readonly(command: list[str], runner: Path, marker: dict) -> list[str]:
    """Allow only installed Python inspection helpers with authenticated files."""
    # Preserve Python launcher flags, but reject -c/-m and any foreign executable.
    executable = shutil.which(command[0]) if command else None
    if not executable or Path(executable).resolve() != Path(sys.executable).resolve():
        raise ValueError("Read-only runner requires the current Python executable.")
    index = 1
    while index < len(command) and command[index] in ("-X", "-B", "-I", "-u"):
        if command[index] == "-X":
            if command[index:index + 2] != ["-X", "utf8"]:
                raise ValueError("Read-only runner accepts only -X utf8.")
            index += 2
        else:
            index += 1
    if index >= len(command):
        raise ValueError("Read-only runner requires an installed helper.")
    script = Path(command[index])
    if not script.is_absolute():
        script = Path.cwd() / script
    script = plain(script, file=True)
    install_root = runner.parent.parent.parent
    files = marker.get("files", {})
    if not isinstance(files, dict):
        raise ValueError("Installed manifest requires a managed file map.")
    try:
        relative = script.relative_to(install_root).as_posix()
    except ValueError as error:
        raise ValueError("Read-only helper is outside this installation.") from error
    if files.get(relative) != sha(script.read_bytes()):
        raise ValueError("Read-only helper differs from its installed manifest.")
    helper_args = command[index + 1:]
    if script == install_root / ".agents" / "skills" / "codebase-wiki" / "scripts" / "doctor.py":
        if helper_args != ["--root", str(install_root), "--format", "json"]:
            raise ValueError("Wiki Doctor requires the exact installation root and JSON output.")
        verify_managed_directory(script.parent.parent, install_root, files)
        return command
    if script == install_root / ".agents" / "skills" / "model-routing" / "scripts" / "routing.py":
        directory = script.parent.parent
        verify_managed_directory(directory, install_root, files)
        if len(helper_args) != 7 or helper_args[0] != "status":
            raise ValueError("Read-only routing accepts status with tool, runtime-root and request-id.")
        keys = helper_args[1::2]
        if len(set(keys)) != 3 or set(keys) != {"--tool", "--runtime-root", "--request-id"}:
            raise ValueError("Read-only routing options do not match status.")
        return command
    tool = script.parent.parent.name
    if tool in TOOLS and script == install_root / ".agents" / "skills" / tool / "scripts" / "review_session.py":
        # Verify imported native code as well as the small CLI entrypoint.
        directory = script.parent.parent
        verify_managed_directory(directory, install_root, files)
        if not helper_args:
            raise ValueError("Read-only runner requires an inspection command.")
        action = helper_args[0]
        if tool == "security-reviewer":
            options = helper_args[1:]
            identity = {"--runtime-root", "--request-id"}
            if action == "capabilities":
                allowed = {"--workspace"}
            elif action == "status" and options.count("--summary") == 1:
                allowed = identity | {"--workspace", "--summary"}
            elif action == "view":
                allowed = identity | {"--artifact", "--offset", "--page-size", "--pointer"}
            else:
                raise ValueError("Security Reviewer accepts capabilities, status --summary or view.")
            return checked_inspection_options(command, options, allowed)
        if tool == "release-reviewer":
            options = helper_args[1:]
            if action in set(ACTIONS) | {"step", "capabilities", "cleanup"} and options == ["--help"]:
                return command
            if action == "capabilities":
                allowed = {"--workspace", "--runtime-root", "--expected-payload-sha256"}
            elif action == "status" and options.count("--summary") == 1:
                allowed = {"--workspace", "--runtime-root", "--request-id", "--summary"}
                if any(option in RELEASE_CURSORS for option in options):
                    checked_inspection_options(command, options, allowed | RELEASE_CURSORS.keys())
                    cursors = [options[i:i + 2] for i, key in enumerate(options) if key in RELEASE_CURSORS]
                    manifest = (directory / RELEASE_CAPABILITY_MANIFEST).relative_to(install_root).as_posix()
                    caps = installed_release_capabilities(script, files.get(manifest))
                    if caps is None or len(cursors) != 1:
                        raise ValueError("Release status requires one authenticated cursor feature.")
                    release_cursor(cursors[0], caps)
                    return command
            elif action == "view":
                allowed = VIEW_OPTIONS - {"--artifact-scope"} | {"--workspace", "--runtime-root", "--request-id"}
            else:
                raise ValueError("Read-only Release Reviewer accepts capabilities, status --summary, or view.")
            return checked_inspection_options(command, options, allowed)
        caps = installed_capabilities(script)
        if caps is None:
            caps = capabilities(command[:index] + [str(script)])
        require_features(caps, ("read_only_inspection",))
        if action == "capabilities" and (len(helper_args) == 1 or
                len(helper_args) == 3 and helper_args[1] == "--workspace" and helper_args[2]):
            return command
        options = helper_args[1:]
        if action == "--help" and not options:
            return command
        if action in set(ACTIONS) | {"step", "capabilities", "cleanup"} and options == ["--help"]:
            return command
        if action == "schema":
            require_features(caps, ("operation_schema",))
            schema_arguments(options)
            return command
        if action == "preflight":
            allowed = {"--workspace", "--project", "--base", "--head", "--workspace-file",
                       "--runtime-root", "--request-id", "--auth-scope", "--draft-format", "--git-timeout",
                       "--no-fetch", "--refresh"}
        elif action == "status" and options.count("--summary") == 1 and "--artifact" not in options:
            allowed = {"--runtime-root", "--request-id", "--workspace", "--summary"}
        elif action == "view" and options.count("--read-only") == 1:
            allowed = VIEW_OPTIONS | {"--runtime-root", "--request-id", "--workspace", "--read-only"}
        else:
            raise ValueError("Read-only runner accepts capabilities, command --help, schema, preflight, status --summary, or view --read-only.")
        return checked_inspection_options(command, options, allowed)
    raise ValueError("This installed helper has no supported read-only inspection contract.")


def checked_inspection_options(command, options, allowed):
    seen = set()
    offset = 0
    while offset < len(options):
        option = options[offset]
        if option not in allowed or option in seen:
            raise ValueError("Unsupported or duplicate read-only helper option.")
        seen.add(option)
        offset += 1 if option in ("--read-only", "--summary", "--no-fetch", "--refresh") else 2
        if offset > len(options):
            raise ValueError("Read-only helper option needs a value.")
    return command

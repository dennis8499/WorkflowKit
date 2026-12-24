# Bound review launch

Use this reference for a supplied `ReviewLaunchRequest/v1` or `ReviewLaunchRequest/v2`, launch diagnostics,
or read-only inspection. The request file is data: its hash and installed binding
fix one Reviewer, request ID, workspace, Repo, branches and native runtime.
Model and effort are fixed in the Workbench task, or inherited from the current CLI.

## Security review

For security-reviewer, require security_review_launch = 1 and a v2 request with a security object.
The diff mode binds two branch names or revisions. Snapshot and commit modes keep both branch
fields empty. Preserve the path, optional local evidence, previous request, deep review flag and
network mode. Follow the installed security-reviewer references/session.md for native step updates.
Use the original bound runner for all other actions. Only the Markdown report is public.

## New and resumed requests

Execute the supplied runner command, changing only `--action`:

```text
python -X utf8 -B <runner> --review-request <request.json> --expected-request-sha256 <sha256> --action start
```

Actions are `preflight`, `start`, `status`, `view`, `check`, `finish` and `cancel`.
`start` validates the request, installed payload and runner identities. For a new
job it runs native read-only preflight before preparing scratch directories or
capturing evidence. Existing jobs enter native start's saved-input validation;
they reuse the saved capture. Merge Reviewer uses compact drafts. Release Reviewer
uses native v3 and prepares its evidence on start. Recovery preserves the saved
draft. `status` returns its summary.

Bound launch verifies the complete request and installed payload on every
invocation. It uses the authenticated capability declaration from
`capabilities.json` for Merge and `release-capabilities.json` for Release.
Packages without a declaration use the native `capabilities` subprocess.

Keep the request file unchanged. For a new launch with a mismatched hash or
binding, regenerate the file through the host. Resume a bound Release request
with its original installed payload and runner. A diagnostic about the executed
path does not prove the user's original input was wrong; compare it with the
bound request. Preflight failures create no native job. Do not repair a failed
path by changing the immutable JSON or silently selecting a different Repo.

For a paged Release result, read the initial `status` summary and repeat
`--action status -- --outcome-cursor <next_outcome_cursor>` until the cursor is
null. Join decoded chunks in order before parsing the outcome. Use
`--action status -- --network-log-cursor <next_network_log_cursor>` separately
for the network log. Each cursor requires its advertised paging feature and
the same bound request. Keep identity options inside the original request.

`view` accepts native paging options after `--`. For example, run

```text
python -X utf8 -B <runner> --review-request <request.json> --expected-request-sha256 <sha256> --action view -- --artifact <hash> --pointer /operations/0/result/lines --offset 0 --page-size 100
```

Use returned continuation offsets and preserve artifact scope. Identity arguments
cannot be added after `--`. `status`, `view` and `preflight` do not prepare a
scratch runtime; native read-only view also leaves paging metrics unchanged.
Native `step` continues through its documented runner command and saved operation
file because it mutates the evidence ledger. Keep its request ID/runtime fixed.
For MergeReviewer v6, run the complete initial step file. For confirmed public
versions it includes a separate, metered Codex CLI Web Search. Check the saved
search and publisher page events, then cite the evidence IDs in the assessment.
Use the installed dependency guide for file and usage lookups. Keep unresolved
checks pending. With `no_fetch`, keep package verification local.

## Advanced launches and inspection

Use v2 only when both the bound runner and the native Reviewer declare support.
Merge accepts `compare_with`. Release accepts `previous_request_id`, `no_fsmonitor`
and `workspace_context.repositories` with a path and a rollout object per peer.
Keep each option in the original hashed request. Only preflight and start receive
these arguments. Never substitute the entry Repo or a different previous ID.
Compare a published report from the same Repo and runtime. A new capture
revalidates the saved publication and pins each declared rollout revision.
Read the native release review-extensions reference for paired deployment and rollback checks.

For a runner declaring `wiki_doctor: 1`, run the managed Wiki
`scripts/doctor.py --root <absolute-install-root> --format json` with
`run.py --read-only --expected-install-manifest-sha256 <digest> --` followed by
the same Python executable, `-X utf8 -B`, and the absolute script and arguments.
Exit codes 0, 1 and 2 indicate success, warnings and errors in the Doctor JSON.

## Legacy command inspection

The original `run.py [--runtime-root PATH] -- COMMAND ...` remains available and
prepares writable scratch directories. For authenticated installed helpers with
the inspection capability, `run.py --read-only -- COMMAND ...` skips this setup.
Merge accepts `capabilities`, `--help`, `preflight`, `status --summary` and
`view --read-only`. Release accepts `capabilities`, command help,
`status --summary` and `view`. Use the bound `preflight` for Release launches.
Use the ordinary command when an older installed Reviewer lacks the capability.

The runner uses `<native-runtime>-workflow-kit` for native review commands and
`<install-root>/.gitlab-workspace/runtime` for other helpers. For a bound action,
`launch.runtime-not-writable` at `prepare_runtime` names the action, request ID
and scratch directory that denied writes. Once that directory is writable,
repeat the same bound action with the original request file.

The managed `runner-capabilities.json` declares the supported tools in
`review_launch_tools`. Its file hash and
`review_launch.py` are authenticated by the installation manifest; copied bindings
also pin the launcher hash. Older bindings continue with the legacy argv protocol.

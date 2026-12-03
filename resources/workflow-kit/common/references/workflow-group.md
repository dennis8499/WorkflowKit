### GitLab Workspace workflow kit

For development, Wiki, Merge Request review and release checks in this Group, first read
`.agents/gitlab-workspace-kit/profile.md`, then invoke the corresponding installed
Skill. Use this Group root and shared `wiki/`; cite sources as `Repo/path`.

Use the workflow's own presentation by default. Load `output-style` only when the user explicitly requests or selects it for this task. Preserve required sections, evidence and completion gates.

Choose the development workflow requested by the user. When BMAD is selected, enter the chosen `wk-*` stage. Use `$wk-build` for a clear change and `$bmad-help` when the stage is unclear. The bundled runtime and 29 Codex Skills live at this Group root, so a
Group has one shared installation. For work in a child Repo, pass its explicit path
to the BMAD workflow. BMAD uses `wiki/` as project knowledge and `_bmad-output/` for
planning and implementation artifacts. Preserve user configuration, memory, render
snapshots and generated output. If status reports `bmadMode: external`, use the
pre-existing BMAD and do not claim the kit's `bmad-workflow` capability. Ensure the
user-provided `uv` runtime is available before running bundled BMAD workflows.

Run every local helper command from an installed Skill through the shared
`.agents/gitlab-workspace-kit/run.py` at the selected installation root, keeping
the original command, working directory and arguments. From a child Repo use the
Group root's absolute runner path. Bundled BMAD instructions include this wrapper;
also use it for Wiki, Reviewer, Python and Node.js helpers. Preserve each
Reviewer's existing `--runtime-root`; for a single Repo, it must name an
authorized writable path outside all Git Repos. If a helper requires an explicit
system temporary directory such as `--context-dir`, place it under the runner's
`<group-root>/.gitlab-workspace/runtime/tmp` directory.

Use `$codebase-wiki` for Wiki maintenance, queries, functional exploration,
static code audit, verification of supplied requirements, ADR, Synthesis, BA/SA/SD, NotebookLM export and archaeology.
Normal queries are Wiki-first; source-first branches follow the Skill's router.
Use the native source inventory and Reviewer read plans. Account for all required
coverage, fixed evidence and unread obligations.
A selected concrete Query follow-up carries its one confirmation through the
bounded update/save and checks. Full Ingest uses the scanner inventory and
per-file coverage ledger; omissions, blocked files or drift remain incomplete.
Preserve user-authored Wiki content, synchronize `wiki/index.md` and append
`wiki/log.md` for durable updates. Raw sources remain read-only during Wiki work.

Use `$merge-reviewer` or `$release-reviewer` with exactly one Repo and explicit
base/head branches. Execute the native Reviewer in the current agent using fixed
model settings. Workbench supplies the task model and effort; copied prompts
inherit the current CLI settings. Use
`.agents/gitlab-workspace-kit/references/reviewer-execution.md` for saving progress,
same-request recovery and publication checks.

For a supplied `ReviewLaunchRequest/v1`, use its bound runner command verbatim;
`.agents/gitlab-workspace-kit/references/review-launch.md` defines launch,
preflight and read-only inspection. Otherwise use the installed native helper's
capabilities and documented arguments. New Merge drafts prefer supported compact
format; existing sessions retain their saved format and fixed evidence.

The native Skill owns review criteria, coverage, authoring and report layout.
Load its stage-specific reference when entering that stage. A successful helper
operation is not a semantic judgment. Preserve the same request and snapshot on
recovery; save concrete progress before handoff. Keep genuine evidence gaps
visible, and publish only the native outcome verified by its receipt. Reports
stay under the selected Repo's `review-reports/`; posting remains a separately
authorized action. Reviewer runtime must remain outside every Git Repo.

Use `$commit-reviewer` for staged Commit drafts or MR readiness on one Repo. Follow its snapshot, evidence and developer confirmation rules. `report` exit 3 delivers findings or pending checks. The developer performs Stage, Commit, Rebase, Push and MR creation.

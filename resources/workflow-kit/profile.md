# WorkflowKit profile

| Request | Skill |
|---|---|
| BMAD goal, planning, implementation, verification or project progress | `$wk-goal` or the requested `$wk-*` stage |
| Wiki query, functional exploration, static audit, requirements verification, diagrams, ADR, synthesis, BA/SA/SD, NotebookLM export or archaeology | `$codebase-wiki` |
| Staged Commit draft or MR readiness for one Repo | `$commit-reviewer` |
| Defects in an explicit base/head diff | `$merge-reviewer` |
| Deployment blockers or new dependencies | `$release-reviewer` |

Run local Python, Node.js and `uv` helpers through the absolute installation runner `.agents/gitlab-workspace-kit/run.py`. Preserve cwd and arguments. Use `run.py -- COMMAND` for normal work and `run.py --read-only -- COMMAND` for supported inspection. Keep the native Reviewer runtime outside Git repositories. Give helpers requiring an explicit temporary directory a path under the installation's `.gitlab-workspace/runtime/tmp`.

For branch reviews, read [reviewer execution](references/reviewer-execution.md). For a supplied `ReviewLaunchRequest/v1`, use its bound command and read [review launch](references/review-launch.md). Preserve fixed model settings, snapshots, draft format and native receipts. CommitReviewer can deliver findings or pending checks with exit 3. The developer owns Stage, Commit, Rebase, Push and MR creation for that workflow.

Use [BMAD execution](references/bmad-execution.md) for the selected stage's runtime, source and delivery. Keep source, installation and task output roots distinct. Use installed capabilities in external mode. Host confirmation applies to actual GitLab-bound deliverables and project-rule diffs.

Install or recover the suite transactionally with the verified manifest. Read [managed tool cleanup](legacy-cleanup.md) for retired files, ownership conflicts or an interrupted upgrade. Preserve user files and settings.

Use the native workflow's presentation rules. Load `output-style` only when the user explicitly requests or selects it.

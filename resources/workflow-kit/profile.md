# WorkflowKit profile

| Request | Skill |
|---|---|
| BMAD goal, planning, implementation, verification or project progress | `$wk-goal` or the requested `$wk-*` stage |
| Wiki query, functional exploration, static audit, diagrams, ADR, synthesis, Git archaeology or ingesting business processes, rules and requirements | `$codebase-wiki` |
| Defects in an explicit base/head diff | `$merge-reviewer` |
| Deployment blockers or new dependencies | `$release-reviewer` |
| Security controls, existing alerts or fix evidence for one Repo, path, commit or diff | `$security-reviewer` |

Run local Python, Node.js and `uv` helpers through the absolute installation runner `.agents/gitlab-workspace-kit/run.py`. Preserve cwd and arguments. Use `run.py -- COMMAND` for normal work and `run.py --read-only -- COMMAND` for supported inspection. Keep the native Reviewer runtime outside Git repositories. Give helpers requiring an explicit temporary directory a path under the installation's `.gitlab-workspace/runtime/tmp`.

For reviews, read [reviewer execution](references/reviewer-execution.md). For a supplied `ReviewLaunchRequest/v1` or `ReviewLaunchRequest/v2`, use its bound command and read [review launch](references/review-launch.md). Preserve fixed model settings, snapshots, draft format and native receipts.

Use [BMAD execution](references/bmad-execution.md) when selecting or running a native stage, resuming a ticket, or handing off a BMAD deliverable.

Install the suite transactionally with the verified manifest. If the installer rejects a previous version, use a new target and migrate user-owned data manually. Read [managed tool cleanup](legacy-cleanup.md) for ownership conflicts or older separately installed tools. Preserve user files and settings.

Use the native workflow's presentation rules. Load `output-style` only when the user explicitly requests or selects it.

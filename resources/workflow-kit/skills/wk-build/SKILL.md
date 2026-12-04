---
name: wk-build
description: Implement a clear WorkflowKit change, bug fix or Story with BMAD Build.
---

# Build a change

Use `bmad-build` by default. Select `bmad-build-auto` only when explicitly requested, synchronous subagents are available, a sandbox Git add/commit probe passed, and the worktree is clean. When Auto is unavailable, report the missing condition and offer ordinary Build. Diagnose blocked records before retrying and start a follow-up review for completed records.

Run the selected renderer through `run.py`, then `uv render_skill.py`. Read the single workflow file it prints. Follow [BMAD execution](../../gitlab-workspace-kit/references/bmad-execution.md) for completion and handoff.

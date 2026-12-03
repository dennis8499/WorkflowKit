---
name: wk-build
description: WorkflowKit /build 或工作台「開始明確變更」用於實作 Bug 修正、明確變更或 Story。
---

# /build — 實作與修改

Use bmad-build by default. Use bmad-build-auto only when explicitly requested and the Host or current session has verified synchronous subagents and actual sandbox git add/commit support. Otherwise explain the missing capability and offer ordinary Build. Auto requires a clean worktree; a blocked record must be diagnosed before retry, and a done record starts a follow-up review rather than an ordinary resume. Preserve the native renderer: run.py → uv render_skill.py → the single workflow.md printed to stdout.

Follow the [shared BMAD execution rules](../../gitlab-workspace-kit/references/bmad-execution.md) for the selected stage, helper runner and handoff.

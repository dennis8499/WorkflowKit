---
name: wk-build
description: Implement a clear WorkflowKit change, bug fix or ticket with BMAD Build.
---

# Build a change

Use `bmad-build` by default. Select `bmad-build-auto` only when explicitly requested, synchronous subagents are available, a sandbox Git add/commit probe passed, and the worktree is clean. When Auto is unavailable, report the missing condition and offer ordinary Build.

Use the verified `ticket <ref>` or the selected plan path. Resolve a `blocked` record with the Product Owner before retrying. Send `built` work to review or acceptance, and use a follow-up review when explicitly requested. Follow [BMAD execution](../../gitlab-workspace-kit/references/bmad-execution.md) for rendering and handoff.

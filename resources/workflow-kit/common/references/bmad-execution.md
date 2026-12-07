# Run the selected BMAD stage

1. Resolve the capability in the [entry registry](bmad-entrypoints.json). Verify the native skill exists, including in external BMAD. If it is missing, report which capability is unavailable and ask `bmad` for installed choices.
2. Follow the native skill and its current stage references. Run bundled Python helpers through the installation's `.agents/gitlab-workspace-kit/run.py`, using the original working directory and renderer arguments. Use the user's language and consult the local `wiki/` and source when they provide project context.
3. Use the verified BMAD output root and active initiative for native tickets and plans. Pass the explicit target Repo in a Group. For a supplied ticket reference, verify the container and native reference before resuming. Read state from the ticket and plan, where `built` is ready for review and `done` records acceptance.
4. Use the Host-provided source and delivery binding. A GitLab Issue task may make local commits with the supplied `(#IID)` in every new title. Push, Draft MR or Issue creation, Wiki updates and review publication require Host confirmation of the actual deliverable. Deliver manual tasks as local artifacts. Apply project-rule proposals after the user confirms the diff.

The managed install has one `_bmad/` runtime per selected root. Workspace overrides live in `_bmad/custom/config.toml` and user overrides in `_bmad/custom/config.user.toml`. Keep memory, render snapshots and `_bmad-output/` results. Update managed BMAD through WorkflowKit.

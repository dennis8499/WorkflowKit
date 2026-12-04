# Run the selected BMAD stage

1. Resolve the capability in the [entry registry](bmad-entrypoints.json). Verify the native Skill exists, including in external BMAD. If it is missing, report the unavailable capability and use `bmad-help` when installed to find available choices.
2. Read the native Skill and current stage references. Run its renderer through the installation's `.agents/gitlab-workspace-kit/run.py` with the original cwd and arguments. Follow its completion marker and retain the artifacts, progress and evidence for the same task.
3. Use the Host's fixed source, task output root and delivery binding. A GitLab Issue task may make local commits with the supplied `(#IID)` in every new title. Push, Draft MR or Issue creation, Wiki updates and review publication require Host confirmation of the actual deliverable. Deliver manual tasks as local artifacts. Apply project-rule proposals after the user confirms the diff.

The managed install has one `_bmad/` runtime per selected root. Pass the explicit Repo path to child workflows. User overrides live in `_bmad/config.user.toml` or `_bmad/custom/`. Keep memory, render snapshots and `_bmad-output/` results.

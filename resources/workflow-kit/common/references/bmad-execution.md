# Run the selected BMAD stage

Use the [entry registry](bmad-entrypoints.json) to resolve the selected capability. Check that its native Skill exists, especially with external BMAD. Read that Skill and the references for its current stage. Follow its renderer and completion marker. Load a dependency when the stage calls for it.

Run helpers through the installation root's `.agents/gitlab-workspace-kit/run.py` with their original cwd and arguments. Use the Host's fixed source, task output root and delivery binding. Keep local artifacts, progress and evidence.

A GitLab-bound Issue task may create local commits. Include the supplied `(#IID)` in every new commit title. Push, Draft MR or Issue creation, Wiki updates and review publication require Host confirmation of the actual deliverable. In a manual task, deliver the artifacts locally.

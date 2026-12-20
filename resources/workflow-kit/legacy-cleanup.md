# Legacy tool cleanup

WorkflowKit 3.0.0 installs into a new target and does not directly upgrade
WorkflowKit 1.x or 2.x installations. Use a separate target and manually migrate
user-owned data. Keep the old installation intact until the new one is verified;
do not copy installer-managed Skills or manifests into the new target.

For older separately installed Wiki or Reviewer tools, remove only the exact
paths reported by the installer, after saving local changes. Preserve `wiki/`,
`docs/work/`, `review-reports/`, exports, locks, unrelated Skills and user text in
managed documents. Separately installed development tools are outside this kit's
ownership and are not removed or used as an installation blocker.

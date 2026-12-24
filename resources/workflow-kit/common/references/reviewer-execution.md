# Native reviewer execution

Run the requested native Reviewer in the current agent. Workbench model and effort
are fixed by the task; a copied prompt uses the current CLI settings.

1. Validate the supplied bound launch before loading authoring examples. Use the
   exact request, paths and runtime. An existing job resumes its fixed sources;
   a new Merge job selects advertised compact authoring.
2. Read the native Skill and its review rules. Read complete required changes,
   necessary versions and evidence-linked consumers. Load authoring and output
   examples when writing the draft. Use UTF-8 JSON files rather than shell-built
   JSON; preserve one-element arrays.
3. Save each semantic work unit. Merge's advertised `atomic_authoring` operation
   saves compact updates and a bounded checkpoint together. Release uses its
   native updates/progress interface. Helpers never supply semantic judgments.
4. Run native check, repair actionable authoring errors on the same request, then
   finish and verify the publication receipt. Publication and review completeness
   are separate: deliver genuine necessary gaps in the published outcome.

For SecurityReviewer, follow the installed security-reviewer/SKILL.md. Review the fixed
control evidence and known alerts within the supplied scope, then deliver one Markdown report.
Only public dependency advisories may be checked online, and only if no_fetch is false.

For Merge v5, verify changed lines on the relevant side, including deleted
lines, then check dependency versions, business behavior and consumer impact.
For Release, review deployment candidates and rollout order. Replay a pending
update from its original file. Resolve unread evidence before declaring the
review complete. Follow [review launch](review-launch.md) for paged results.

For a bound v2 comparison, use the supplied request without adding any flags.
When starting an unbound comparison through the native CLI, use
`--compare-with` for Merge or `--previous-request-id` for Release with a
verified report from the same repository and runtime. Keep a supplied launch
request unchanged. Finish open jobs with their original helper before upgrading.

After interruption, inspect native status and its saved draft/checkpoint. Continue
unread pages and unfinished decisions; reconcile an older draft hash before using
its navigation notes. A helper response, saved artifact or ended model turn does
not prove publication or semantic completeness. Preserve cancellation and unknown
dispatch states. Already published reports are opened or cleaned up, not reviewed
again to reconcile an outdated conversational summary.

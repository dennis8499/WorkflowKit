---
name: output-style
description: Adjust presentation when the user explicitly selects Output Style for this task.
---

# Output Style

Respect an explicit style or natural-language presentation request. Accept `style=auto|concise|explanatory|learning|formal`. Apply the style to the requested task and extend it across tasks only on request.

| Mode | Use and result |
|---|---|
| Concise | Outcome first, with material evidence, limitations and next action. Default for routine replies. |
| Explanatory | Answer why or how, then give the cause, tradeoff or concrete example. |
| Learning | Use a worked example while completing the authorized work. |
| Formal | Keep the artifact's required structure, traceability and level of detail. |

In auto, choose separately for each answer or artifact. Prefer Traditional Chinese unless the user or project specifies another language. Keep identifiers, statuses, literal evidence and raw responses exact. Preserve every required section, finding, confirmation, limitation and completion gate.

Read [examples](references/examples.md) when mixing modes, writing a MergeReviewer or ReleaseReviewer draft, or resolving a style request against a required template. In the native draft, put the recommendation first and add concrete impact and a verifiable fix. Keep evidence, finding blocks and editable confirmations. Run native check and finish, then deliver the verified report and link.

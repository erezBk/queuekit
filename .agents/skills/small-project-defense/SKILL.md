---
name: small-project-defense
description: Prepare to defend an implemented assignment through code-grounded explanations, retrieval practice, and optional live-change rehearsal.
---

# Defend a small project

Ground every explanation in the actual brief, code, decision records, and executed tests. Reuse [small-project-skills](../small-project-skills/SKILL.md) working records. Match the user's request: explain, quiz, or rehearse. Readable agent explanations are useful; independent retrieval is the evidence that the human can explain the system.

## Build an explanation from evidence

Use the existing decision log. For important choices connect requirement → choice → alternative → accepted cost → evidence. Distinguish an implemented guarantee from an intention or a future improvement. Correct documentation that overstates behavior. Explain how a representative request crosses the frontend, transport, business logic, and persistence, including one relevant failure path. Point to the interfaces and tests that demonstrate the claims.

Prioritize questions a reviewer could reasonably ask about this particular assignment: responsibility and data ownership, communication and consistency where distributed, validation and error behavior, why the test seams were chosen, what is not tested, and what would change under a materially different requirement. Ask about actual trade-offs rather than rewarding architectural vocabulary.

## Practice retrieval

When the user requests rehearsal, ask one focused question and wait for their answer before revealing a model answer. Give specific feedback grounded in the code: accurate points, missing implications, and any mismatch with implemented behavior. Let the human explain again when helpful. Record a short follow-up note only for gaps worth revisiting; a teaching workspace is unnecessary.

## Practice a live change

Use rehearsal only when requested. Choose a small, plausible requirement change involving an existing interface and tests; agree on the scenario and level of assistance. Isolate practice from the submission using the repository's supported branch or worktree workflow, or a scratch copy. Preserve the submitted baseline and user's changes.

Let the human drive. Use a predictable sequence to reduce cognitive load:

1. Restate the changed observable behavior and what remains invariant.
2. Locate the public seam and the closest relevant test.
3. Predict the affected path and smallest coherent change.
4. Write or adapt a test, observe failure, implement, and rerun relevant checks.
5. Explain the result and any trade-off introduced.

Follow [tdd](../tdd/SKILL.md) for seam agreement; use prior confirmed seams where applicable. Provide hints according to the agreed assistance level rather than silently completing the exercise. End by comparing predicted and actual impact. Distinguish aided completion from independent completion and keep practice changes separate unless the human asks to incorporate them.

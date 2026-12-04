# Job runtime timeout enforcement

Status: not implemented; optional assignment feature awaiting design. No timeout
policy or implementation/test scope has been accepted. This note records the gap
found in the 2026-12-04 checklist audit; it does not authorize implementation.

Source: assignment PDF page 7, Nice to Have: job timeout enforcement.

## Current behavior

Workers renew leases while a handler runs. A healthy handler can run indefinitely;
the renewable lease is an ownership bound, not an execution-time limit. DB/broker
operation timeouts, outage waits and shutdown drain bounds serve other purposes.

## Questions to resolve

- Limit each execution attempt, the whole job across retries, or both? Choose
  defaults, configuration and whether job types require different limits.
- When does the budget begin and does it include action, checkpoints, ownership
  pauses or finalization? Use a clock suitable for elapsed time.
- How should timeout stop a handler, and what isolation is required for work that
  ignores async cancellation? External effects can finish despite local stopping.
- What durable error/outcome is recorded, and does timeout use normal retries and
  the existing charged-attempt budget? Preserve ownership checks and reconcile
  uncertain writes rather than introducing a second finalization authority.
- How does timeout interact with lease loss, shutdown draining, batch checkpoints
  and successful completion at the deadline?

## Verification to agree before implementation

Demonstrate a healthy renewing handler exceeding its runtime limit, no premature
timeout below the limit, durable outcome and retry/exhaustion behavior, and safe
ownership/completion/shutdown races. Confirm behavioral seams and deterministic
clock/action controls before adding tests.

Future-session handoff: [implementation task](../gap-tasks/job-timeouts.md).
Task preparation does not accept the unresolved policies or test controls.

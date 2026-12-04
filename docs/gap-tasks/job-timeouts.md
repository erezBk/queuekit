# Implement job runtime timeout enforcement

Missing optional assignment feature. Read ../nice-to-have/job-timeouts.md and the
worker recovery topic. Job leases currently renew indefinitely for healthy actions;
leases and operation/shutdown timeouts do not implement a runtime limit.

## First design question

Recommend a configurable per-attempt elapsed-time limit as the smallest starting
scope; this is not accepted. Resolve start/end of the budget, whether pauses,
checkpoints and finalization count, timeout outcome and ordinary retry/exhaustion
behavior, and overlap with completion/lease loss/shutdown before implementation.
Do not interpret this task as agreement on a duration or new API field.

## Implementation constraints

Use monotonic elapsed time; keep DB token/lease authority and uncertain-write
reconciliation. Do not refund a committed attempt. Preserve automatic batch resume
and manual reset. Do not promise stopping noncooperative CPU code or already-issued
external effects using async cancellation alone. Avoid adding such handlers here.

## Acceptance and evidence to agree

A held healthy action times out despite successful lease renewals; a below-limit
action completes; timeout outcome/backoff/exhaustion is durable; completed/stale
owners cannot be overwritten. Cover relevant completion/shutdown/checkpoint races
with deterministic existing process gates and real Store/DB tests. Confirm new
controls and test scope, demonstrate the real composed behavior, run the complete
regression gate and update design/DECISIONS/README/coverage/AI_USAGE.

Do not start by implementing arbitrary timeout defaults or failure semantics.

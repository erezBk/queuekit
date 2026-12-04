# Implement job runtime timeout enforcement

Status: implemented and verified on 2026-12-04. Earlier proposal sections below
are retained as history; the accepted policy and completion evidence supersede
them. Read ../nice-to-have/job-timeouts.md and the worker recovery topic.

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

## Accepted policy — 2026-12-04

User explicitly agreed after the detailed explanation, superseding the unresolved
policy statements above. See [authoritative agreement](../nice-to-have/job-timeouts.md#agreement--2026-12-04).
Implementation reused existing approved process/action/item gates,
HTTP/Store and wire-fault controls; no new test seam for the initial slice. Local
interview explanation is in ignored `interview-prep/job-timeouts.md` as requested.

## Completion evidence — 2026-12-04

Implemented configurable positive finite `QUEUEKIT_JOB_TIMEOUT_SECONDS` (default
60), fixed monotonic allowance around action/batch execution, typed
`execution_timeout` via existing conditional fail/reconcile, and Compose/example
configuration. Finalization, ownership, accounting and checkpoint mechanisms remain
authoritative. No new schema/API or production test switches.

TDD: first held-action test failed before implementation, then passed in 9.49s.
Expanded checks passed 8 in 58.22s plus 3 in 27.27s, using the existing real-service
process/HTTP/Store/wire controls. Full isolated gate exited 0 in
`queuekit-spec06-990e6d269994`: **140 passed in 403.71s**, Ruff lint/format (59 files),
query plans, all earlier Compose journeys/restart plus renewable action timeout
and successful retry, and independent cleanup on success/failure. Runtime/test
snapshot unchanged after passing; later changes only record evidence/handoffs.
See [full coverage and limitations](../nice-to-have/job-timeouts.md#completion-evidence--2026-12-04).

Commands:

```sh
python3 scripts/check-gaps.py tests/test_timeouts.py
python3 scripts/check-spec06.py
```

Interview note: ignored `interview-prep/job-timeouts.md`, as requested. No frontend
changes or checks. DLQ/autoscaler implementation explicitly deferred by the user.

# Assignment gap handoffs

Current result on `impl/server-gaps`: two-worker proof and runtime timeouts are
implemented and verified. User explicitly deferred DLQ and autoscaling
implementation for this session. The [DLQ specification](dlq.md) consolidates all
accepted policies and verification seams for a future session; no DLQ runtime,
tests, CLI or topology was added. Autoscaler policy remains unaccepted.

Read AGENTS.md, assignment-plan.md Resume here, system-design.md and the relevant
open-question/topic entries first. Keep completed JobLog output intact: no log
persistence is planned or permitted. Preserve the user's existing changes.

| Task | Status | Suggested order |
| --- | --- | --- |
| [Two-worker demonstration](two-workers.md) | Implemented; targeted and complete gate passed | First |
| [Job runtime timeouts](job-timeouts.md) | Implemented; 140-test complete gate/Compose/cleanup passed | Complete |
| [Poison-message DLQ](dlq.md) | Agreed specification and seams; implementation deferred to a new session | Future session |
| [Queue-load autoscaling](autoscaling.md) | Explicitly deferred for this session; not implemented | Future user instruction required |

The original ordering was a recommendation. Current explicit user instructions
control scope: two tasks are complete; DLQ is a specification for a new session;
autoscaling is deferred. Reuse accepted policy/test seams and confirm materially
new controls before writing additional tests. Original planning-only statements
in historical topic records do not reopen agreements.

Baseline: JobLog full isolated spec06 gate exit 0, 128 tests in 310.03s plus Ruff,
query plans, composed journeys/restart and independent cleanup. This evidence
predates these tasks and does not verify the new work. Implementation sessions
must record their actual changed-source checks and update coverage/decisions.

Current completed gate: `queuekit-spec06-990e6d269994`, exit 0, 140 tests in 403.71s,
Ruff/query plans/all earlier Compose journeys plus timeout/retry, retained restart
and independently confirmed cleanup. This verifies two-worker/timeouts, not DLQ or
autoscaling. User explicitly requested DLQ specification for a future session and
no DLQ/autoscaler implementation in the current session.

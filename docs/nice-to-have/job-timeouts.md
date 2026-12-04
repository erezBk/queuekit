# Job runtime timeout enforcement

Status: policy agreed and implemented/verified on 2026-12-04. Earlier proposals
below are historical; agreement and completion evidence supersede them.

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

## Current implementation discussion — 2026-12-04

User authorized implementation, but has not yet accepted this first proposal:
configurable 60-second per-attempt monotonic budget starting at owned execution;
action work, batch checkpoints and ownership pauses count. Once those finish,
finalization uses existing lease/outage bounds, avoiding conversion of uncertain
successful completion into timeout. Expiry cancels cooperative action work and
records `execution_timeout` via ordinary failure/retry/exhaustion, retaining charged
attempts and durable batch prefix. Lease loss and shorter shutdown drain still
win; no blocking CPU interruption or external-effect reversal is promised. Existing
real process/action gates, HTTP/Store and wire reconciliation seams are candidates
for verification; materially new controls still require confirmation. Awaiting
user answer; no timeout code or tests written.

### Explanation follow-up — still a proposal

User requested clarification, not acceptance. Explain the execution timer as a
fixed allowance for one attempt, independent of the renewable ownership lease.
Waiting in the queue or retry backoff does not count; the timer starts when owned
execution begins, after claim/ack handling. Batch items share one attempt budget;
checkpointing and ownership pauses do not reset or pause it. A replacement attempt
gets a fresh budget and resumes the durable prefix. A 60s default is a conservative
demo setting, not measured tuning; configure globally without a new job API field.
On expiry, stop cooperative execution and attempt ordinary conditional failure;
if DB authority cannot be confirmed, leave recovery to resolve the claim rather
than forcing a timeout write. Finalization means saving or reconciling the result
or failure after execution ends; existing bounds still apply there. This accepts
that total processing time may exceed 60s. Async cancellation cannot undo effects
or guarantee hard interruption. Per-job lifetime deadlines/type-specific limits
and subprocess isolation add scope and are not proposed for this first version.
Awaiting policy agreement; no new code, tests or accepted design change.

## Agreement — 2026-12-04

User explicitly accepted the explained policy and requested a local interview note.
Use globally configured `QUEUEKIT_JOB_TIMEOUT_SECONDS`, positive finite seconds,
default 60; no new submission field or database column. Each attempt starts its
monotonic allowance at owned execution after claim/ack handling. Actions, batch
checkpoints and outage pauses count; queue waits/backoff and final outcome saving/
reconciliation do not. Every new attempt gets a fresh budget. Timer expiry stops
cooperative action work and uses ordinary conditional failure with safe error
`execution_timeout`; attempts remain charged, automatic retry preserves checkpoints
and exhaustion remains FAILED. Failure history outcome stays `failed` with that
error code. Existing lease/outage/drain bounds and authority still take precedence.
Uncertain writes retain serialized reconciliation; unresolved ownership leaves
recovery responsible. Finalization may exceed the execution allowance but remains
bounded. CPU isolation, whole-job lifetime budgets, per-type/API overrides and
undoing external effects remain outside scope. Local reasoning and interview
questions: `interview-prep/job-timeouts.md` (Git-ignored).

Verification reuses previously approved real HTTP/process/action/item gates, Store
and wire-fault seams and existing row-lock controls. No new controls are proposed
for the first held-action timeout/retry/exhaustion slice.

## Completion evidence — 2026-12-04

Implemented `Settings.job_timeout_seconds` / `QUEUEKIT_JOB_TIMEOUT_SECONDS` with
positive finite validation and default 60, exposed in Compose/.env.example. The
worker scopes an asyncio monotonic timer around action/batch execution only and
distinguishes that budget's expiry from a DB operation TimeoutError. Typed timeout
uses existing fail/reconcile/supervision; no persistence/API/schema change.

The first held-action test failed before implementation, then passed in 9.49s.
Expanded targeted runs: **8 passed in 58.22s**, plus **3 passed in 27.27s** covering
DB pause and committed/rolled-back checkpoint uncertainty. Coverage also includes
healthy renewal beyond an original lease, backoff/exhaustion, below-limit success,
prefix resume, committed/rolled-back completion reply loss beyond the execution
budget, shorter drain, stale-owner rejection and invalid configuration. Each run
independently confirmed owned cleanup. No materially new control or test seam.

Full isolated `python3 scripts/check-spec06.py` exited 0 in
`queuekit-spec06-990e6d269994`: **140 tests in 403.71s**, pinned Ruff lint/format
(59 files), query plans, all earlier Compose journeys, retained-volume restart,
new composed renewable-action timeout followed by successful retry, migration-
failure gating and independently checked success/failure cleanup. Runtime/test
source unchanged after this gate; later edits only record evidence/specification.

Limits: cooperative async cancellation, possible effects before checkpoint,
separately bounded finalization beyond 60s, finite fault/interleaving coverage,
no whole-job lifetime bound/CPU isolation/per-job API override. No frontend code
changed or frontend-specific checks rerun. DLQ/autoscaling remain unimplemented
by explicit user deferral. `interview-prep/job-timeouts.md` is Git-ignored.

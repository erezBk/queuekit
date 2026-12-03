# Spec 05 — Execute reports and resumable batches

Status: implementation authorized on 2026-12-03 by direct user request. The user
separately approved the proposed HTTP/real-process, public Store/PostgreSQL and
wire-fault seams, including bounded test-only item gates. D1–D6 guide this delivery;
the earlier draft-only handoff is superseded. Fresh final verification passed; see the completion evidence below.

## Outcome and baseline

Submit an immediate or scheduled mock report and retrieve its file URL. Submit a
batch, observe durable percentage progress, interrupt execution and see automatic
retry resume from the completed prefix. Exhaust the claim budget, manually retry
with the expected cycle, and observe a fresh run from item zero.

Sources of authority:

- [Spec 04 completion evidence](04-recover-safely-from-failures.md#completion-evidence-and-limitations),
  baseline commit `b1b86ab` (`Implement spec 04 safe failure recovery and verification`):
  recorded 87 passing tests, Ruff, query plans, Compose journeys and owned cleanup.
  This is prior evidence, not a suite rerun during drafting.
- [System design](../system-design.md), [batch topic](../design-questions/04-batch-processing.md),
  [API models](../design-questions/09-api-contract.md#mock-payloads-and-successful-results),
  [schema](../design-questions/08-database-schema.md),
  [retry policy](../design-questions/03-retry-policy.md) and
  [ownership](../design-questions/02-worker-crash-recovery.md).
- [Assignment requirements](../assignment-plan.md), [decision summary](../../DECISIONS.md)
  and [open register](../open-design-questions.md).

At the spec 04 baseline, code validates both payloads but Store.submit rejects their execution.
The jobs table already constrains batch checkpoints to 0–item count and batches to
1–10 items; Job.from_row already derives progress. Manual retry resets checkpoints;
automatic failure/recovery preserves them. Worker currently dispatches email/webhook,
with lease supervision, outage pause, conditional finalization and bounded drain.
There is no production checkpoint-write operation. Extend these concrete boundaries.

The system-design opening still says specs 00–03 are implemented; its later spec 04
resolution and the completion record supersede that stale overview. This draft does
not reinterpret old milestone limitations as current runtime behavior.

## Scope and exclusions

Enable report/batch submission and execution through existing immediate/scheduled,
outbox, claim, retry, listing, cancellation and retrieval paths. Add sequential
item execution, durable conditional checkpointing and uncertainty reconciliation.
No new HTTP endpoint, table, dependency or migration is expected.

All actions remain simulations: no generated/downloadable file, report engine,
provider call, item schema, per-item job/history, parallel items, partial result,
production failure switches or exactly-once guarantee. Do not add random report/batch
failures: process death and lease recovery already provide real failure journeys.
Worker presence, diagnostic health and submission closure stay spec 06. Existing
DLQ, aging, PENDING delivery repair, maintenance monitoring, cleanup and general
request-byte limits retain their deferred status. No frontend work is included.

## Acceptance criteria

1. **Submission and validation.** All four agreed types work. Report requires a
   nonempty report_type and object parameters; batch requires 1–10 arbitrary JSON
   values in items. Preserve opaque values and order, including null, nested arrays
   and repeated values. Empty/oversized lists and invalid outer models return 422
   before key lookup. Existing representability checks remain. New batch rows start
   with checkpoint 0 in the submission transaction; non-batch checkpoint stays NULL.
   Immediate submissions atomically create an outbox intent; future ones wait for
   scheduler eligibility. Matching key replay returns the current job unchanged;
   conflicting original input returns 409, including changed item order/content.
2. **Report result.** Mock report waits 3–5 seconds and returns only
   {"file_url":"https://example.com/mock-reports/<identifier>"}. The URL is a mock
   reference, not evidence that a file exists. Progress stays null. Persist result,
   COMPLETED status and matching attempt finalization atomically under valid ownership.
   Resolve uncertain completion without repeating the report action in that attempt.
3. **Sequential work.** One claimed batch processes the stable list in order from
   completed_item_count. Wait a small delay per item, then commit its checkpoint
   before beginning the next item. Items have no separate retries or queue prompts.
   A batch that starts with count N processes index N next; a count equal to total
   skips every action and proceeds to conditional finalization.
4. **Conditional checkpoint.** Lock the job before sampling DB wall time. Only the
   current PROCESSING token with lease_expires_at > now may advance a batch count
   from expected N to N+1, within bounds. Reject skips, regressions, wrong type,
   stale token, expiry and terminal jobs. A duplicate request for the same already
   committed N+1 may confirm that write without advancing again. Checkpointing
   changes no budget, ownership TTL, attempt outcome, lifecycle status or result.
5. **Observable progress.** GET and list return checkpoint-derived
   {completed_items,total_items,percent}, with percent rounded to two decimals.
   For three items, counts 1 and 2 display 33.33 and 66.67. Partial results remain
   null; successful completion returns {total_items:N,processed_items:N}.
   At count N, progress is 100 even while PROCESSING, SCHEDULED or FAILED; it never
   independently proves completion. Completion must reject an incomplete batch and
   must not manufacture progress by setting its count to total.
6. **Automatic resumption and exhaustion.** Failure/recovery, promotion and claim
   preserve the checkpoint. A replacement attempt resumes after the committed
   prefix and uses a fresh token with one charged claim. Death after item action
   but before checkpoint commit can repeat that item. Death after the last checkpoint
   but before completion consumes the claim; another available claim may finalize
   without item actions. Exhaustion still yields FAILED, even at 100%, without an
   extra claim or inferred success. Preserve existing backoff/history/error rules.
7. **Manual reset and cancellation.** Expected-cycle guarded retry resets checkpoint
   to 0 with all existing summary resets and one fresh pending intent atomically;
   history remains. Old tokens and uncertain checkpoint requests cannot change the
   new cycle. Cancel pending/scheduled batches without resetting partial progress;
   processing cancellation still conflicts. Stale prompts cannot execute cancelled work.
8. **Uncertain checkpoint.** After a write error, pause item progression and retain
   job/token/expected count and the fact that the item action already returned.
   Fresh job-row locking must serialize inspection with the original transaction.
   If the same unexpired owner has N+1, confirm it; if it has N, retry only the
   checkpoint write after confirmed ownership, never the item action. If ownership
   changed/expired, stop. Inconsistent counts are visible invariant failures.
   Bound reconciliation by existing outage and conservative local lease limits.
   A later owner's count, or a reset cycle, cannot confirm the old owner's write.
9. **Races and supervision.** Checkpoint versus renewal/recovery/completion/manual
   reset serializes under existing job-first locking and post-lock time checks.
   Recovery winning rejects old writes; checkpoint winning preserves its count
   through later recovery. Observed DB loss blocks the next item and checkpoint
   progression until conditional ownership confirmation. Keep heartbeat/watchdog
   active during item actions, checkpoint I/O, reconciliation and finalization.
   Lease/drain expiry stops local tasks without a fabricated business failure.
   Broker loss does not stop valid DB-owned execution. Unexpected faults fail visibly.
10. **Regression and evidence.** Preserve specs 01–04 behavior, including HTTP errors,
    idempotency, priority exception, history, drain and ownership safety. Record fresh
    bounded real-service checks and independently confirmed owned-resource cleanup.
    Do not claim exactly-once effects, exhaustive fault coverage or throughput guarantees.

## Implementation decisions

The direct implementation request authorizes these choices; verification controls
were separately explicitly approved. Retained alternatives explain accepted costs.

| ID | Recommendation and reason | Alternative / accepted cost if selected |
| --- | --- | --- |
| D1 | Reuse current submission models/schema; initialize completed_item_count=0 only for new batches in the atomic INSERT and remove the temporary type restriction. | Separate type-specific submission paths duplicate idempotency/scheduling logic. No migration needed for the existing constraints. |
| D2 | Add a public Store checkpoint operation taking job ID, token and expected prefix N, plus a serialized reconciliation operation. Return explicit confirmed/retryable/lost outcomes; inconsistent prefix is an invariant error. Token fixes cycle identity. Permit only N→N+1 and same-owner confirmation of N+1. | Absolute-count writes can skip work; action replay after an unknown COMMIT can repeat unnecessarily. Extra locked reads/transactions are an accepted cost. No checkpoint receipt/history table: ownership loss means stop, not prove historical checkpoint attribution. |
| D3 | Keep the async Worker lifecycle; add report and sequential batch handlers with a narrow execution context for token-bound checkpointing and ownership readiness. Report delay uniform 3–5s; batch delay fixed 0.2s per item. Check readiness before each new item and before checkpoint writes. | A generic handler/plugin engine or per-item workers add abstraction/orchestration without a requirement. Cooperative gates cannot revoke an external action already started; all current actions are simulated. |
| D4 | Preserve existing Store.complete for all types but guard batch completion with count==total under the same lock; derive the batch summary from durable total. Keep final checkpoint and completion as separate commits. | Combining them removes a real 100%-before-finalization state and changes the agreed recovery case. Separate commits add a transaction and possible extra charged claim. No special completion budget exception. |
| D5 | Store only the current prefix in jobs; add no attempt checkpoint snapshots or public attempt endpoint. Continue deriving progress from immutable payload/count. | Historical snapshots improve diagnostics but require schema/API scope. Current attempt history proves claims/outcomes, not which items a past attempt processed. Real provider key scope remains deferred. |
| D6 | Extend test-only execution gates with job/cycle/attempt/item-index events before action, after action/before checkpoint and after checkpoint/before next item or finalization. Reuse real wire COMMIT-loss controls for checkpoint ambiguity. | Sleep-only interruption cannot prove the boundary crossed. Gates must be bounded, causally acknowledged and absent from production entry points/payloads. No production item failure probability is introduced. |

## Approved verification seams and controls

Existing seams remain accepted through spec 04. The user explicitly approved the
new checkpoint operations, item gates and scenarios before their tests were written.

| Seam | Behavior covered | Real dependencies, controls and limitations |
| --- | --- | --- |
| Public HTTP plus real role processes | Report URL, immediate/future batches, validation/replay/conflicts, intermediate progress, cancellation, actual death/resumption, exhaustion and manual reset | Real PostgreSQL/RabbitMQ/API/worker/maintenance; test-only action delay/gates. Observe public state through HTTP, including list. Gate item indices establish skipped committed prefixes and possible uncheckpointed repeats. Does not prove provider deduplication or every SQL interleaving. |
| Public production Store against real PostgreSQL | Prefix bounds, same-owner duplicate confirmation, incomplete-completion rejection, stale-token/cycle rejection, expiry, recovery/checkpoint and completion races, rollback | Owned fixtures and external row-lock barriers establish each winner and post-lock expiry. Observe through Store get/inspect/checkpoint operations. No private method assertions or mocked Store. Fixtures do not demonstrate actual process death. |
| Real PostgreSQL wire-fault boundary | Lost checkpoint COMMIT response with commit/rollback, original transaction still in flight, ownership loss/new cycle before reconciliation | Existing finite wire faults and deferred-COMMIT barriers; demonstrate reconciliation blocks until original resolution. Action gate records that the same live attempt does not repeat its completed item while reconciling. No exhaustive partition matrix. |

Include one-item, mixed-value and ten-item batches; invalid 0/11 item boundaries;
three-item rounding; same-value items identified by position; checkpoint 0/partial/full
recovery; and full-checkpoint exhaustion/manual reset. Reuse previous regression
cases instead of duplicating every fault combination for each type. Include DB pause
and graceful/bound-exceeded drain while a batch is held at an item/checkpoint boundary.
Use shortened valid lease/backoff settings only in explicitly recorded controlled
scenarios; production defaults and arithmetic remain separately checked.

Deliver `python3 scripts/check-spec05.py`, extending the existing fresh owned-resource
Docker/Compose harness with earlier regressions, Ruff, query plans and new journeys.
A future Docker-capable CI runner can invoke that same command; no CI service is
requested. No new host dependency or public test-control endpoint is needed.

## Implementation sequence

1. Enable report submission/execution and prove an HTTP result, then future eligibility
   and unchanged idempotency/validation behavior for the newly enabled types.
2. Enable batch submission with zero progress; implement one conditional checkpoint
   red/green slice at Store, then sequential HTTP completion and intermediate progress.
3. Add checkpoint reconciliation with actual COMMIT-reply loss/rollback and bounded
   pause/ownership-loss cases. Prove the next item waits for durable confirmation.
4. Demonstrate real death after a partial checkpoint, automatic resume, last-checkpoint
   finalization gap, exhausted budget and guarded manual reset. Force relevant races.
5. Complete regression/drain checks, reproducible demo, fresh harness/cleanup evidence,
   code/design reconciliation, README/DECISIONS/AI_USAGE updates, review and commit.

Use small behavioral red/green steps at confirmed seams; do not write all tests first.

## Reproducible demonstration to deliver

In an isolated project, submit report {report_type:sales,parameters:{}} and retrieve
its completed mock URL with null progress. Submit batch items ["A","B","C"]. Hold
after checkpoint 1, show 33.33% through HTTP, kill the owned worker and allow lease
recovery/backoff. Restart and show the next item action is index 1 (B), then completed
summary {total_items:3,processed_items:3}. Record claim counts and recovery outcomes
through the separate public Store inspection seam.

Separately kill after an action before its checkpoint to demonstrate possible repeat;
kill after the final checkpoint to demonstrate 100% without COMPLETED. With budget
remaining, finalize in a fresh claim without item actions; with exhausted budget,
show FAILED at 100%. Submit expected_retry_cycle to retry, hold before item zero,
and show attempts=1 in the new cycle and count 0 before its first checkpoint.
Release and complete. Include a checkpoint lost-reply journey showing serialized
confirmation/retry without action replay in the same attempt. Clean and independently
verify only owned resources.

## Completion evidence and limitations

Implementation is present. Incremental real-service checks observed the failing
submission, checkpoint and incomplete-completion contracts before implementation,
then verified report and sequential batch execution, checkpoint ambiguity, process
death/resumption and bounded supervision. Baseline evidence above remains historical.

Final `python3 scripts/check-spec05.py` exited 0 on 2026-12-03 for owned project
`queuekit-spec05-bc624bd0a6fb`: **113 passed in 263.96s**, pinned Ruff check/format,
representative listing query plans and every spec 01–05 Compose journey passed.
The composed report returned its mock URL with null progress. The `[A,B,C]` batch
showed 33.33% through GET/list, then actual SIGKILL and automatic recovery; attempt
2 began at index 1 (B) and completed with `{total_items:3,processed_items:3}`.
Public Store history confirmed claim 1 `lease_expired`, claim 2 `completed`.
Process tests separately verified uncheckpointed repetition, final-checkpoint
replacement/exhaustion/reset, live checkpoint COMMIT-loss/rollback without action
replay, DB pause and renewable/bounded drain. Store lock barriers verified expiry,
completion interleavings and later-owner/new-cycle rejection. Existing default
backoff/budget, HTTP/transport/priority and recovery regressions passed.

The harness independently confirmed removal of its containers, volumes, network
and unique image. The incremental project's containers, volumes and network were
also independently confirmed absent; its shared development image tag was retained.
An earlier snapshot passed 111 tests but failed Ruff on a test line-length issue;
its owned cleanup passed. That issue was fixed before the final 113-test snapshot.
Final host-source Ruff also passed; the final frozen image supplied runtime evidence.
`git diff --check` passed. Source/comment-only documentation reconciliation followed;
no application behavior changed after the final snapshot.

Checkpointing permits repeated mock actions in the action/commit gap and cannot stop
an already-started stale external effect. A later claim still costs an attempt even
if all items were checkpointed. Historical per-attempt item progress and real provider
idempotency remain outside scope. Spec 06 remains pending.

Review scope: the production Store/Worker changes, new and modified behavioral
tests, fault controls, composed demo and harness, plus affected design/user records.
Spec review checked submission, progress, ownership/uncertainty, recovery/reset and
exhaustion against criteria 1–10. Engineering review checked job-first lock order,
post-lock time, COMMIT acknowledgement, token retention, supervision and test-control
isolation. No new endpoint/schema/dependency or unrequested spec 06 behavior was added.
The simple worker loop and Store operations retain existing module ownership;
no generic handler engine or per-item orchestration was introduced.

Verified implementation commit: `5716414` (`Implement spec 05 reports and resumable
batches`) on `impl/spec-5`. The following evidence-only commit records this revision;
it changes no runtime code or test behavior.

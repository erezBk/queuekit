# What is a batch job, and how does it resume after failure?

Status: agreed conceptual behavior. Exact payload/result schema, empty-batch policy,
and checkpoint storage details remain open. External actions are mocked.

## What does the assignment require?

A batch processes multiple items with a small delay per item, reports percentage
progress, and returns a summary. Progress is specifically associated with the batch
type, not an execution percentage for email, webhook, or report jobs.

## Are items independent sub-jobs, and do they run in parallel?

Agreed: one claimed job processes an ordered, stable list sequentially. Items do
not have separate queue messages, lifecycle rows, ownership leases, or retry budgets.
Parallel item execution and parent-child orchestration are not in the chosen scope.
Sequential processing lets a single completed-prefix count represent the checkpoint.
The payload and item order stay stable across automatic retries and manual cycles.

## Follow-up: what is the checkpoint, and what is progress?

Persist an integer completed_item_count after each successful item, using a
conditional write that checks the current ownership token and unexpired lease.
It means the first N items have a committed checkpoint. Derive percentage from
that count and total item count; do not reconstruct the count from rounded percentages.
Exact storage/response representation and behavior for an empty list remain open.
Non-batch jobs do not have meaningful batch progress; null versus omitted API fields
is still an API-contract choice.

Example: for [A, B, C, D], count 2 means 50 percent and the next item is C.
Advancing the count must be monotonic within a cycle, remain within item bounds,
and reject stale owners. Concrete SQL and database constraints remain for implementation.
The worker must stop advancing work if it learns that it cannot retain ownership.

## Follow-up: how do automatic and manual retries differ?

Automatic retries preserve completed_item_count and resume at the next item.
Claiming an automatic retry must not reset that checkpoint or its derived progress.
Manual retry starts a fresh cycle, resets the count and batch progress to zero in
the same transaction as its other resets, and processes the list from the beginning.
Attempt-history rows remain. Whether to store checkpoint/progress snapshots on
attempt rows for historical display remains open.

If all items have been checkpointed but job completion was not committed, a later
attempt can skip item processing and finalize the result. It still consumes a claim
under our agreed attempt budget. If the budget is exhausted, recovery marks FAILED;
it does not silently grant another claim or infer job completion from the count.
A special completion-reconciliation policy has not been approved.

## Follow-up: can an item repeat despite checkpointing?

Yes. Process item C, then crash before committing its checkpoint: the next attempt
processes C again. Recording the checkpoint first would instead risk skipping work
that never happened. A checkpoint provides resumability, not exactly-once effects.
Even with checkpoints, a paused stale worker can resume external work after takeover;
conditional database writes alone do not stop that external action.

## Follow-up: what do we assume about external-action idempotency?

All assignment handlers simulate their actions; no real email, webhook, or report
provider integration is planned. The agreed external-action contract is:

- When repeating an action is unacceptable, assume the receiving service supports
  and honors a stable idempotency key for the same logical action across retries.
- When repetition is acceptable, an execution can simply be retried without that
  deduplication requirement.
- The external-action key differs from submission idempotency and from the fresh
  per-claim ownership token. Reusing an ownership token as the action key would not
  deduplicate another attempt.
- Item actions that must not repeat need item-specific stable logical identities.
  Whether manual retry means replaying the same logical action or intentionally
  authorizing a new effect must be explicit before defining key scope across cycles.
  Resetting a checkpoint does not itself authorize a duplicate external effect.

Provider-side deduplication is a stated assumption for a future real integration,
not something this mock system enforces. A real integration would need verification
of provider key scope, retention, payload matching, and behavior after ambiguous
responses. Without that support, we cannot promise non-repetition for arbitrary
external actions; another mechanism or an accepted duplication risk would be needed.

## Alternatives and accepted costs

Restarting every automatic attempt is simpler but repeats already-checkpointed mock
work. A sequential checkpoint supports resumption at the cost of a conditional
persistence update per item. Parallel items require richer checkpoint tracking;
independent child jobs require additional orchestration. Neither is needed here.

## Remaining questions

- Batch input validation, size limits, empty-list behavior, and result summary fields.
- Physical checkpoint storage and percentage rounding/API presentation.
- Whether historical attempts record their starting/ending checkpoint snapshots.
- Error representation remains open; the retry topic records the agreed retain-while-waiting, clear-on-claim summary behavior.
- External-action key scope across manual cycles if real integrations are added.

## API contract agreement supersedes related open HTTP/model questions

User accepted [the complete API contract](09-api-contract.md). It resolves full
submission comparison scope/normalization, validation ordering, lifetime key bindings,
mock input/results and empty-batch rejection, public checkpoint/progress representation,
cancellation and manual-retry routes/responses, and structured execution/HTTP errors.
Earlier entries marking those questions open are historical. Durable original-input
representation (including any schema change), concurrent SQL protocol, numeric size
limits, DB clock details and historical attempt exposure remain open. No implementation
authorized; automatic/manual retry and ownership invariants remain unchanged.

## Input-scope refinement agreed

User selected a maximum of ten items and no item-content validation. Preserve agreed
nonempty policy: 1–10 arbitrary JSON values, not only objects. Validate outer items
array/count with Pydantic; treat values as opaque sequential mock units. No item IDs,
fields or nested schemas. Original object-only API proposal is superseded; checkpoint,
progress and retry semantics remain unchanged. General request-size limits are separate.
See [API contract](09-api-contract.md#validation-refinement-pydantic-and-mock-batch-scope).

## Spec 05 concrete implementation — 2026-12-03

The user requested implementation and explicitly approved the proposed real-service
verification seams and item gates. This resolves the historical implementation-open
entries above. Use the existing prefix column and outer 1–10-value validation; add
no item/history schema. `Store.checkpoint(id, token, expected)` advances only one
item or confirms the same already-committed step. Fresh locked reconciliation checks
the same unexpired owner before confirming N+1 or permitting a write retry at N.
Unexpected counts are invariant failures; ownership loss stops the caller.

The worker uses the retained job/token to checkpoint each 0.2s mock item before
starting the next. It never repeats a returned action merely because its checkpoint
COMMIT reply was lost. Heartbeat/watchdog and readiness supervise the entire loop.
Completion separately requires the durable count equal the total and derives the
summary; it cannot create progress. Automatic failure/recovery preserves prefixes,
manual reset clears them, and waiting cancellation retains them. A finalization-only
replacement still costs a claim; full-prefix exhaustion remains FAILED.

Historical per-attempt prefix snapshots and an attempt HTTP endpoint are omitted:
current jobs expose progress and existing history exposes claims/outcomes. This avoids
schema/API scope at the accepted cost of no historical per-attempt item attribution.
Real external-action key scope stays deferred. See spec 05 for finite evidence.

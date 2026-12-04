# What counts as an attempt, when should a failed job retry, and what happens after exhaustion?

Status: attempt accounting agreed, including the known pre-handler crash gap.
Recovery rescheduling and the shared scheduling path are agreed. Configurable 30s/60s delays without jitter are agreed for the initial implementation.
Separate durable attempt history is agreed. Jitter is deferred; exact history
fields/retention and API presentation remain open. Manual retry grants a fresh
cycle preserving stored max_attempts (initially 3). Expected-cycle checks and 409 Conflict on stale/ineligible
requests are agreed; current-cycle summary resets and started_at semantics are agreed. Remaining
response details are open.

## Requirements and existing decisions

The brief requires exponential backoff, three attempts, terminal FAILED status
after exhaustion, and manual retry of failed jobs. Its example delays are illustrative.
We already agreed on database-authoritative lifecycle, outbox publication, atomic
claims, and lease/token-based recovery.

## Follow-up: when does an attempt count?

Agreed: increment the attempt counter in the same transaction that commits
a successful claim and its fresh ownership token and lease. Three attempts means
one initial execution opportunity plus at most two automatic retries.

- A queued message alone does not consume an attempt.
- A rejected duplicate claim does not consume an attempt.
- A successful claim consumes an attempt, even if the process crashes before the
  handler starts. The database cannot reliably distinguish that crash from one
  after an external action began.
- A handler failure consumes the already-counted attempt; do not increment again.
- Lease expiry consumes the already-counted attempt; recovery does not increment
  again. A later successful retry claim increments the next attempt.

The claim must check the attempt budget atomically as well as eligibility.

Alternative: count only reported failures. This avoids charging pre-handler crashes
but can allow repeated crashes to evade the limit indefinitely. Separate delivery
and execution budgets offer finer control but add policy and bookkeeping.

## Known gap: an attempt can be consumed before handler execution

A worker can commit its claim, incrementing attempts, and crash before invoking
the handler. This consumes budget despite no useful execution. Repeated crashes
in this window can exhaust all three attempts without the handler ever running.
This is a known, accepted limitation of the initial design, not a claim that every
counted attempt performed work.

We count committed claims because the persisted record cannot reliably establish
how far an unresponsive worker got. Recovery must not assume no external action
occurred or refund an attempt based only on an expired lease or missing logs.

### Possible refinements if time allows (not committed scope)

- Prepare handler-independent resources before claiming and start execution promptly
  after commit, avoiding unnecessary work between claim and handler invocation.
  This can reduce the vulnerable interval but cannot eliminate process crashes.
- Consider separate bounded claim/delivery and execution budgets if the distinction
  proves useful. This adds state and recovery policy; moving an increment to a
  separate handler-start write simply moves the uncertainty window.
- Add attempt-level diagnostics to help investigate claim-to-handler delays.
  Missing telemetry is not proof that the handler or an external action never ran.

Revisit after the core flow works. Any changed accounting must preserve bounded
recovery and define behavior for ambiguous execution; no refund or separate budget
has been approved. Lease/heartbeat tuning affects detection and false expiry, but
does not remove the claim-to-handler crash gap.

## Follow-up: when should another attempt become eligible?

Agreed: persist a future `available_at` timestamp using exponential backoff.
For an expired lease, measure the delay from the persisted recovery transition,
not from the original claim or lease deadline. Recovery detection therefore adds
to the total time before another attempt. Handler-reported failure can use the
same path, measuring from its persisted failure transition.

The timestamp is an earliest eligibility time, not a promised execution time.
Scheduler polling, publication, queue backlog, and worker availability can add delay.
Workers do not sleep while holding a job through its retry delay.

Agreed defaults: a configurable base delay of 30 seconds and multiplier of 2.

| Failed attempt | Next action |
| --- | --- |
| 1 | Schedule attempt 2 after 30 seconds |
| 2 | Schedule attempt 3 after 60 seconds |
| 3 | Mark FAILED without an automatic retry |

For failed attempt number n with budget remaining, delay = base_delay * 2^(n - 1).
Measure from the persisted failure/recovery transition as described above. Tests
and demonstrations may configure shorter delays without changing the policy.

### Follow-up: should retry delays include jitter?

Agreed: no jitter initially; add it later as a deferred improvement. Fixed delays
are easy to observe and verify. Accepted limitation: many jobs failing together
can retry together and create another load burst. Jitter will spread retries over
time; its distribution, bounds, and verification remain to be designed when added.
It is not a prerequisite for the initial implementation.

Concrete database clock semantics remain open.

## Follow-up: what should failure and recovery transitions look like?

Agreed recovery flow:

1. Periodically find PROCESSING jobs whose leases have expired.
2. Atomically recheck PROCESSING status, the current ownership token, and lease
   expiration before changing anything. A stale scan must not undo a newer claim
   or another recovery process's transition.
3. Invalidate the old ownership token and lease, and record the expired attempt's
   outcome. Leave the attempt count unchanged: its claim already consumed it.
4. If budget remains, set SCHEDULED and `available_at = recovery transition time
   + retry delay`, committing these changes together.
5. If the budget is exhausted, set FAILED with no automatic republication.

Record the outcome in a separate job_attempts table, atomically with the job
transition. Exact error fields and history retention remain open. Handler failure uses an ownership-checked transition and can share
the same SCHEDULED waiting state and scheduling path.

### Shared path for initially scheduled jobs and delayed retries

Agreed: both use SCHEDULED with a future `available_at`. A scheduler atomically
changes due SCHEDULED jobs to PENDING and inserts their outbox records in the
same database transaction. The outbox publisher subsequently publishes job IDs.
The next successful worker claim increments the attempt counter.

Recovery does not publish a retry immediately or create an immediate delivery
obligation while it is still waiting. The durable SCHEDULED row records waiting
work; the scheduler creates publication intent when it makes that work PENDING.

Recovery and scheduling are distinct responsibilities, not necessarily separately
deployed services. Their placement, polling intervals, and exact concurrent
selection/locking implementation remain open.

### What if the previous queue message still exists?

An old message may remain reserved or be redelivered even after rescheduling
creates a fresh publication. Duplicate messages are expected. Atomic database
claims enforce current eligibility through PENDING status and attempt budget;
transitions into PENDING establish time eligibility. Workers do not recheck available_at.
The outbox preserves publication intent; it does not eliminate duplicates.

Receiving a queue message does not necessarily remove it. What to acknowledge,
defer, or redeliver for SCHEDULED, PROCESSING, terminal, missing, or obsolete jobs,
and for database errors or uncertain claim commits, remains open. For each case
we must identify what guarantees future delivery if work remains. See
[Q1 in the open questions register](../open-design-questions.md#q1-what-happens-to-a-queue-message-when-its-job-cannot-be-claimed).

## Follow-up: what does manual retry reset or preserve?

Agreed: manual retry of a FAILED job starts a fresh cycle using the stored max_attempts (initially 3) on the
same job. Preserve its ID, type, payload, and prior attempt records. Increment
`retry_cycle`, reset the current cycle's `attempts` to zero, and make it immediately
PENDING with outbox intent, all in one transaction conditional on still being FAILED.
Initialize the original cycle as 1; each accepted manual retry advances it by one.
The next successful claim consumes attempt 1 of that cycle and creates its history row.
Automatic retries within each cycle use the same configurable 30s/60s delays.

Each attempt row records its cycle and within-cycle attempt number. Three attempts
is the default automatic budget per cycle, not a lifetime limit. Each additional
cycle requires an explicit manual request against a FAILED job.

Alternative: grant one additional attempt. This limits each intervention but can
require repeated user action for transient failures after the underlying problem
is fixed. A fresh cycle reuses the normal bounded automatic-retry behavior.

### Follow-up: how do repeated manual-retry requests avoid starting another cycle?

Agreed: require `expected_retry_cycle` in the manual-retry request. Expose the
current `retry_cycle` in job-status responses so clients can target the failed cycle
on which the user's decision was based.

```json
{
  "expected_retry_cycle": 1
}
```

Atomically require BOTH status FAILED and retry_cycle equal to the expected value
before advancing the cycle, resetting attempts, making PENDING, and inserting
outbox intent. This is optimistic concurrency control; a separate read followed by
an unconditional transition would reintroduce a race.

An immediate double-click cannot advance the same failed state twice. More subtly,
if the first response is lost and cycle 2 later fails, a delayed repeat targeting
cycle 1 cannot accidentally authorize cycle 3. A new explicit request targeting
failed cycle 2 is required for that.

A known job that is not FAILED or no longer matches the expected cycle returns
HTTP 409 Conflict, with a clear explanation and current cycle/status so the client
can refresh. The returned state is a snapshot, not a guarantee against later changes.
This prevents duplicate authorization; it does not replay an earlier successful
response. A general request-idempotency-key mechanism has not been added.

Accepted cost: clients must send the cycle they observed. Endpoint path, successful
response shape/status, validation and missing-job responses remain open. Preserve historical
attempts. Whether queue messages carry a cycle or delivery generation remains open
with the delivery protocol; this HTTP precondition does not settle that question.

### Follow-up: what does the current job summary show after manual retry?

Agreed: the job row describes the current cycle; job_attempts preserves execution
history. Apply these resets in the same accepted manual-retry transaction as the
cycle increment, status transition, and outbox insertion:

| Field | Action |
| --- | --- |
| status | Set PENDING |
| retry_cycle | Increment by one |
| attempts | Reset to 0 |
| error and result | Clear |
| Batch checkpoint and progress | Reset completed_item_count and derived progress to zero; progress is batch-only |
| started_at and finished_at | Clear |
| ownership_token and lease_expires_at | Clear |
| available_at | Set to now, making work immediately eligible |
| ID, type, payload, priority, created_at | Preserve |
| Prior attempt rows | Preserve |

The job's started_at means the first committed claim in the current cycle.
Set it on that first claim; automatic retries preserve it; manual retry clears it.
Individual attempt records retain their own claim timestamps. These are not proof
of physical handler-start time. Clearing finished_at removes the prior cycle's
summary timestamp; finished_at is populated for all terminal cycle outcomes as
defined below.
The job's original created_at does not change across cycles.

Alternative: retain the previous cycle's error on the current row until another
attempt succeeds. We chose clearing it to avoid a new PENDING cycle displaying
an old error or progress. Earlier outcomes remain available in attempt history.
Automatic retries preserve the agreed batch checkpoint and its progress; see
[batch processing](04-batch-processing.md). Automatic-retry error summaries follow
the agreed policy below.

### Follow-up: where is previous attempt history preserved?

Agreed: use a separate `job_attempts` table linked to the job. The job row describes
current state; attempt rows explain the execution opportunities and outcomes that
led to it. This supports transparent job behavior and later user-facing diagnostics
without overwriting earlier failures when the job changes state or is manually retried.

Create one attempt row in the same transaction as each successful claim, including
the attempt-counter increment, fresh ownership token, and lease. A rejected or
rolled-back claim creates no committed attempt record.

Finalize the matching attempt atomically with the job's completion, failure, or
expired-lease recovery transition. Worker writes retain current-token/unexpired-lease
checks; recovery checks the expired current claim. A stale worker must not overwrite
an attempt already finalized by recovery, even though its old token remains in history.

Conceptual attempt data includes job reference, attempt identity/claim token,
claim timestamp, outcome_recorded_at, outcome, and error details.
Exact columns, types, constraints, indexes, and retention remain for schema design.
Each attempt includes the agreed retry-cycle identifier and within-cycle attempt
number; exact database types and constraints remain for schema design.

Claim time is not proof of handler start. Likewise, recovery recording LEASE_EXPIRED
means ownership expired, not that the worker was dead, no work happened, or an
external action failed. A recovery timestamp is when the system records that
outcome, not a known physical execution-end time. These distinctions matter when
we later expose durations and performance information.

Alternative: append history to a JSON property on the job. We chose separate rows
for clearer per-attempt records and queries, accepting another table and transactional
updates. This is structured execution history, not a replacement for general job logs.
Detailed history is additional agreed scope beyond the brief's minimum counters.
User-facing response shape, history pagination, and performance metrics are still
open; no frontend has been added to scope.

## Agreed decision and reasoning

Count attempts on committed claims, with a default budget of three attempts per
cycle (one initial attempt and up to two automatic retries). Duplicate deliveries and
failed claims do not consume budget; failure reporting and recovery do not charge
an already-counted attempt again. The claim checks and increments the budget atomically.

The user explicitly accepted the pre-handler crash gap and requested that it remain
visible for possible refinement. Recovery invalidates expired ownership and either
reschedules with persisted exponential backoff or marks exhausted jobs FAILED.
Initial future jobs and delayed retries share the SCHEDULED-to-PENDING scheduler
transition, with outbox insertion atomic with becoming PENDING.

Configurable delays of 30 seconds then 60 seconds, without jitter initially, are
agreed. Separate attempt history is also agreed: create on claim and finalize with
job outcome in the same transactions, preserving earlier records across manual retry.
Jitter is deferred. Exact history schema/retention and presentation, concrete database
clock semantics, scheduler deployment, queue acknowledgement/delivery protocol, and
remaining manual-retry endpoint/response details remain open. Manual retry
clears the previous cycle summary atomically; started_at tracks the first committed
claim in the current cycle and is preserved across automatic retries. Expected-cycle preconditions and 409 Conflict on stale/ineligible requests
are agreed. Manual retry grants a fresh cycle using the stored max_attempts (initially 3), preserving
job identity, payload, and historical attempt rows.

## Follow-up: how does batch progress interact with automatic retry?

Agreed: automatic retries resume a sequential batch from its durable completed-item
count and preserve its derived progress. Manual retry resets both for the new cycle.
An item can repeat if its action finishes before checkpoint commit. Progress applies
only to batch jobs. See [the batch decision](04-batch-processing.md), including the
provider-idempotency assumption for actions whose repetition is unacceptable.

## Follow-up: what does the current error show between automatic attempts?

Agreed: retain the latest failure while waiting for another automatic attempt,
then clear it atomically when the next claim commits. Preserve earlier errors in
job_attempts, including the outcome recorded by expired-lease recovery.

| State or event | Current job error |
| --- | --- |
| SCHEDULED after failure/recovery | Latest attempt's recorded failure/outcome |
| Scheduler transitions to PENDING | Preserve that error |
| Next successful claim becomes PROCESSING | Clear error in the claim transaction |
| FAILED after budget exhaustion | Preserve the final failure/outcome |
| COMPLETED | Clear error with the completion transaction |

The claim still preserves a batch's completed-item checkpoint and derived progress.
A failed/rejected claim does not clear anything. History finalization and current
job outcome stay transactional; clearing the summary must never erase attempt history.
This distinguishes why a job is waiting from the currently running attempt's state.
Exact error representation and public response shape remain open.

## Follow-up: which timestamps describe job completion versus attempt outcomes?

Agreed: use jobs.finished_at for the current cycle's terminal transition and
job_attempts.outcome_recorded_at for each attempt's recorded outcome. Replace the
earlier provisional job field name completed_at with finished_at. The brief asks
for completion timestamps without prescribing physical column names.

| Event | jobs.finished_at | job_attempts.outcome_recorded_at |
| --- | --- | --- |
| Active attempt | Empty | Empty for that attempt |
| Attempt fails; automatic retry remains | Empty | Set when failure is recorded |
| Lease recovery schedules another attempt | Empty | Set when recovery finalizes that expired attempt |
| Job succeeds | Set with COMPLETED | Set for the successful attempt in the same transaction |
| Failure/recovery exhausts budget | Set with FAILED | Set for the final attempt in the same transaction |
| Pending/scheduled job cancelled | Set with CANCELLED | No attempt is created by cancellation; previous attempts unchanged |
| Manual retry accepted | Clear for the new cycle | Preserve all previous attempt rows |

Set each timestamp atomically with its corresponding persisted outcome/state
transition. Scheduler and claim do not populate finished_at. A job cancelled before
its first claim can have finished_at while started_at remains empty. started_at
continues to mean the first committed claim of the current cycle.

Attempt outcome_recorded_at explains when each historical attempt was finalized;
job finished_at alone cannot show where time went across attempts and retry waits.
After recovery, outcome_recorded_at is the database's outcome recording time, not
a known physical execution-end time. Likewise claim time is not proven handler-start
time. These timestamps support an observable lifecycle timeline, not exact handler
runtime measurement. Concrete database clock/transaction-time semantics remain open.

Core retry behavior is now agreed. Schema/retention, API representation, database
clock details, scheduler mechanics, and queue-delivery integration remain tracked
for their relevant topics; this is not a claim that every implementation contract
in this document is resolved.

## Schema follow-up: preserve the configured budget snapshot

User explicitly agreed that manual retry preserves jobs.max_attempts while resetting
attempts to zero. Copy the configured default (initially 3) at submission; configuration
changes affect new jobs, not existing jobs or their later manual-retry cycles.
Earlier three-attempt examples describe the initial default, not a refresh from
current configuration. Existing eligibility, expected-cycle checks, atomic resets
and outbox creation remain unchanged. See [schema S8](08-database-schema.md#s8-agreement-preserve-budget-on-manual-retry).

## API contract agreement supersedes related open HTTP/model questions

User accepted [the complete API contract](09-api-contract.md). It resolves full
submission comparison scope/normalization, validation ordering, lifetime key bindings,
mock input/results and empty-batch rejection, public checkpoint/progress representation,
cancellation and manual-retry routes/responses, and structured execution/HTTP errors.
Earlier entries marking those questions open are historical. Durable original-input
representation (including any schema change), concurrent SQL protocol, numeric size
limits, DB clock details and historical attempt exposure remain open. No implementation
authorized; automatic/manual retry and ownership invariants remain unchanged.

## Spec 02 concrete implementation

User approved spec 02 D1–D6 and verification controls on 2026-12-03. The implemented
failure transaction locks job before DB wall-time sampling, validates current
unexpired ownership and unresolved matching cycle/attempt, and atomically records
history plus scheduled/failed summary. Default deadlines are outcome_recorded_at
+30s / +60s, with a configurable finite positive base and multiplier 2, no jitter.
Stored budgets survive configuration/manual retry; future failures use current delay
configuration. Startup checks representability for new-job budgets; legacy deadline
overflow rolls back safely. No schema expansion or policy snapshot was added.

Manual retry serializes FAILED/expected-cycle checks with increment/reset/outbox,
retaining original input/budget/history and resetting batch checkpoint when present.
Ambiguous retry requests return 503 and preserve the original expected cycle if
resent. Failure reconciliation locks before history and recognizes recorded outcomes
after later state changes; it never reruns the action. Unconfirmed reconciliation
permits no further failure write. The scheduler is an independent maintenance task,
using bounded locked due batches. Recovery remains spec 04. See spec 02 for evidence.

## Spec 04 recovery uses the same retry persistence

Authorized by the user’s 2026-12-03 implementation request. Expired recovery and
owner failure share the concrete history/summary/backoff write after separate
eligibility checks. Recovery records lease_expired, never charges/refunds an attempt,
and preserves checkpoint/start time/input/budget. Backoff starts at the post-lock
recovery DB sample (30s/60s defaults), with no intent until scheduler promotion.
Exhaustion records FAILED/finished_at at that same sample and preserves terminal
available_at. Guarded manual retry still grants a new cycle, preserving old history.

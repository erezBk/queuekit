# Which system is the source of truth for a job, and what responsibility does the queue have?

Status: agreed at the architectural level. Database/queue products and concrete
claim, acknowledgement, scheduling, and recovery protocols remain open.

## What does source of truth mean?

The authoritative record determines whether a job exists, its current status, and
whether a worker may execute it. If queue contents and database state disagree,
we need a defined rule for resolving that disagreement.

The brief requires both relational persistence and queue/cache technology. It
leaves the division of responsibility to us.

## Why start here?

Submitting a job normally involves two writes: persist the job and publish it to
the queue. Without a coordination mechanism, either write order has a failure gap:

- Database first: a crash before queue publication leaves a saved job without a message.
- Queue first: a worker can receive a message before the job is durably saved;
  a failed database write can leave a message without a job.

Changing the order alone does not make the writes atomic.

## What are the alternatives?

| Approach | Responsibility | Main cost |
| --- | --- | --- |
| Database owns lifecycle; queue carries job IDs | Workers validate and claim against persisted state; queue delivery prompts an execution attempt | Need a way to recover missing deliveries and tolerate repeated or stale messages |
| Queue owns execution delivery; database records job state | Queue controls reservation and redelivery; database supports status and results | Cancellation, retries, and recovery still need coordination with database state |
| Database owns lifecycle and work selection; cache/queue provides notifications | Workers select eligible jobs from the database; notifications can reduce polling | More database scheduling work; must justify the queue's role against the brief |

## Agreed responsibility split

Use the relational database as the authority for lifecycle and eligibility, with
job IDs carried by the queue. This fits status queries, cancellation, idempotency,
and conditional state changes around a durable job record.

The database owns lifecycle and execution eligibility. A transactional outbox
preserves publication intent. Workers use an atomic conditional database claim
before executing. Queue reservation and database claim ownership still need a
concrete protocol.

## Follow-up: how do we close the two-write failure gap?

Choose a transactional outbox: save the job and an unpublished outbox record in
one relational database transaction. A publisher repeatedly sends outstanding
records to the queue and marks them published only after publication succeeds.
The publisher may run alongside an existing process; its deployment is undecided.

```mermaid
sequenceDiagram
    participant A as API
    participant D as Database
    participant P as Outbox publisher
    participant Q as Queue
    A->>D: BEGIN transaction
    A->>D: Insert job
    A->>D: Insert unpublished outbox record
    A->>D: COMMIT both records
    D-->>A: Commit succeeds
    Note over A,D: Crash before commit: neither record persists
    Note over A,P: Crash after commit: publication intent survives
    P->>D: Read outstanding outbox record
    D-->>P: Job ID and outbox record ID
    P->>Q: Publish job ID
    Q-->>P: Publication accepted
    Note over P,Q: Crash here: later publication may duplicate the message
    P->>D: Mark outbox record published
```

The two database inserts must share the same transaction. Writing an outbox
record in a later transaction would recreate the original failure gap.

An unavailable queue leaves the record outstanding for retry. A crash after
publication but before marking it published causes another publication attempt.
This deliberately accepts duplicates to avoid silently forgetting publication.
Eventual publication assumes a running/restarting publisher, retrying outstanding
records, and services eventually becoming available. Queue acceptance and durable
retention depend on the queue's configuration; the outbox alone does not recover
a message lost after it was marked published.

An alternative is reconciliation that discovers eligible jobs needing delivery.
The outbox makes publication intent explicit and commits it with the state change,
at the cost of an extra table and a publisher loop. Reconciliation may still be
useful for later recovery, but is not our chosen primary publication mechanism.

## Follow-up: how does the claim handle duplicate messages?

Each worker attempts a single atomic conditional database change. Conceptually:
change an eligible job from PENDING to PROCESSING and record ownership, only if
it is still eligible. Exactly one concurrent contender can make that transition.
Execution starts only after the successful claim transaction commits.

```mermaid
sequenceDiagram
    participant Q as Queue
    participant W1 as Worker A
    participant W2 as Worker B
    participant D as Database
    Q->>W1: Job 42
    Q->>W2: Job 42 again
    W1->>D: Atomic conditional claim of job 42
    W2->>D: Atomic conditional claim of job 42
    D-->>W1: Claim committed: ownership granted
    D-->>W2: Claim rejected: already processing
    Note over W2: Does not execute job
    W1->>W1: Execute job
    W1->>D: Save completion under current ownership
    Note over Q,D: A later duplicate sees COMPLETED and cannot claim
```

Worker A is the illustrative winner; either worker can win. This must not be a
separate read followed by an unconditional update: both workers could read PENDING.
A cancelled or completed job is also ineligible for this claim.

A failed claim is not automatically a reason to discard every message. A message
may refer to work that is not due yet, or to an active claim whose worker later
crashes. Queue acknowledgement/redelivery, delayed eligibility, and worker recovery
must be designed together before implementation.

## Follow-up: does one claim mean exactly one execution?

No. A worker can perform an external action and crash before saving completion.
Recovering the job can repeat that action. Claim ownership, stale-worker protection,
and external-effect idempotency are separate questions for later discussion.

## Follow-up: when to acknowledge a successfully claimed message?

Status: agreed. This first part of Q1 concerns only
a confirmed successful claim commit. Failed claims, database errors, and uncertain
commit outcomes remain separate follow-ups.

Acknowledging tells the queue that this delivery can be removed; it does not mean
the job completed. Agreed timing: after the database confirms the claim commit,
attempt acknowledgement before starting the handler; successful acknowledgement
is not a prerequisite for execution under the failure policy below. The persisted PROCESSING
state, ownership token, and lease already provide a durable recovery path.

If the worker crashes after acknowledgement, expired-lease recovery finalizes the
attempt and either schedules a retry or marks the exhausted cycle FAILED. When a
retry becomes due, the scheduler creates fresh outbox intent. This relies on those
background responsibilities eventually running and services becoming available;
it does not promise another attempt after budget exhaustion. A crash before handler
execution still consumes the committed attempt, as already agreed.

Alternative: acknowledge only after the attempt outcome commits. This retains a
queue delivery during execution, but requires coordinating its reservation or
visibility lifetime with long-running work and the database lease. Redelivery can
occur while the job remains PROCESSING and cannot itself grant execution rights.
This alternative can work, but still needs the agreed database recovery path.

A crash between claim commit and acknowledgement can leave a duplicate delivery;
atomic claims still prevent it from bypassing the current job state. Exact queue
reservation/acknowledgement capabilities and concrete safe retry mechanics remain
to be designed with technology selection. No acknowledgement before confirmed
claim commit is proposed. Post-publication message loss before claim remains Q3.

## Follow-up: a message for another worker's valid PROCESSING claim

Status: agreed. If a rejected claim is reliably classified
from authoritative committed database state as PROCESSING under another worker's
unexpired claim, acknowledge this delivery without executing or consuming an
attempt. Do not infer that classification merely from a zero-row claim result or
a database error. Exact classification queries/transaction semantics remain open.

The existing owner can finish or persist failure. If it stops making progress and
its lease expires, recovery finalizes the attempt and schedules a retry when budget
remains; scheduler/outbox supplies fresh delivery. Thus retaining this duplicate is
not required for that recovery path. This depends on background recovery eventually
running, just like acknowledgement after a successful claim.

A concurrent state change after observation does not require holding the message:
automatic retry waits have durable SCHEDULED state; transition to PENDING creates
outbox intent, and an accepted manual retry also creates outbox intent. A successful
completion needs no further execution. Post-publication delivery loss remains Q3.

Alternative: defer/redeliver the duplicate. This retains an extra prompt but can
cause repeated queue traffic and failed claims while the owner is healthy; it does
not replace lease recovery because delivery alone cannot claim PROCESSING work.
Immediate requeue especially risks a hot loop. Unknown state, an expired claim,
and uncertain commit outcomes are outside this agreement.

## Follow-up: a message for a SCHEDULED job

Status: agreed. Acknowledge a delivery reliably confirmed
from committed authoritative database state to refer to a SCHEDULED job. Do not
execute, consume an attempt, or wait while holding the message. The scheduler
remains responsible for the due SCHEDULED-to-PENDING transition and atomic outbox
insertion, even when available_at has already passed but polling has not run yet.

For example, an old delivery arrives while a failed job waits through backoff.
Removing that old delivery does not remove the persisted waiting job. At its due
time the scheduler creates fresh publication intent. If scheduling races with
acknowledgement, the transition and intent commit together, preserving this path.
Eventual delivery assumes the scheduler/publisher keep retrying and services become
available; post-publication loss remains Q3.

Alternative: defer the queue delivery until the due time. This adds queue timing
and duplicate-handling responsibilities alongside the existing database scheduler.
It retains another prompt but is not required for the agreed scheduling path.

PENDING time eligibility is governed by the subsequent agreement below. Database
errors and unknown state remain separate cases.

## Follow-up: PENDING establishes time eligibility

Status: agreed. Transitions into PENDING establish that the job is ready for
claiming: scheduler promotion checks available_at; immediate submission and manual
retry create immediately ready work. Workers atomically check PENDING and remaining
attempt budget without rechecking available_at. Keep the timestamp for scheduling
and history. Ownership, lease, and conditional finalization rules remain unchanged.

This replaces the earlier redundant claim-time due check. It gives the scheduler
one clear responsibility and prevents a backward clock adjustment after promotion
from undoing readiness. Accepted cost: a bug or manual edit that prematurely sets
PENDING is not blocked by another worker-side time check. All supported transitions
into PENDING must enforce readiness. Concrete clock semantics for scheduling and
leases remain open.

### Earlier repair proposal (superseded, never accepted)

We considered repairing PENDING with future available_at back to SCHEDULED before
acknowledging, or retaining PENDING and deferring its message. Both assumed a second
time gate during claiming. The user questioned that premise, and we agreed to
remove the gate instead. Neither repair nor deferral based solely on a PENDING
job's timestamp is part of the design; use the normal atomic claim path.

## Follow-up: messages for terminal job states

Status: agreed. Acknowledge a delivery reliably classified
from committed authoritative database state as COMPLETED, CANCELLED, or FAILED,
without execution or attempt consumption. A rejected claim alone, cached status,
or database error is insufficient evidence of terminal state. Exact authoritative
classification query/transaction semantics remain open.

COMPLETED and CANCELLED have no outgoing transitions in the current model. FAILED
is terminal for its retry cycle but can move to PENDING through manual retry.
A race is safe: if a worker observes FAILED, a manual retry commits, and then the
worker acknowledges its received delivery, the retry transaction has independently
created fresh outbox intent. The worker acknowledges only this delivery, not all
messages for the job. Never purge by job ID: that could remove the new cycle's
messages. Concrete queue acknowledgement identifiers remain technology-dependent.

This does not resolve whether a delayed old-cycle message may claim a newly PENDING
cycle when it is observed after manual retry. That is the separate generation
contract. Nor does it close Q3's post-publication loss gap. If future features allow
reopening completed/cancelled jobs, their transitions must likewise establish a
durable new-delivery path before this reasoning can be extended to them.

## Follow-up: a message references a missing job

Status: agreed. If a successful authoritative database lookup
reliably confirms that the job does not exist, record a diagnostic with the job ID
and acknowledge only this delivery. Do not execute, create a placeholder job, or
consume an attempt. No dead-letter subsystem is proposed as required scope.

Normal outbox publication reads committed intent, which was saved atomically with
the job. Therefore a correctly published message should not legitimately precede
the initial job commit. A missing record can indicate an invalid message, a bug,
or a job removed outside the currently designed lifecycle. Deletion/retention
behavior has not been designed; this proposal does not authorize deletion.

A database error is not absence. A stale replica, cached negative result, or old
transaction snapshot cannot reliably classify this case. Use an authoritative
lookup with visibility appropriate to the publication ordering; exact query and
transaction details remain open. This does not add a replica deployment.

Alternative: bounded redelivery then quarantine for investigation. It preserves a
payload for diagnosis and accommodates systems that deliberately publish before
persistence becomes visible, but adds policy/state that our committed-outbox flow
does not normally need. Indefinite redelivery of confirmed missing jobs cannot
restore absent records. Database restore/data-loss incidents require explicit
recovery/reconciliation planning; retaining arbitrary messages alone is not a
complete recovery protocol.

### Explanation: bounded redelivery followed by quarantine

Clarification only; no agreement or additional scope. Bounded redelivery means
allowing a message to be delivered again after a delay, but only up to a finite
limit. Illustrative policy: three deliveries total, ten seconds apart, each checking
whether the referenced job exists. These numbers are examples, not selected defaults.
This delivery budget is separate from the job's three execution attempts; no
successful claim means no job attempt is consumed.

If the final permitted delivery still cannot find the job, quarantine means retain
the message and diagnostic metadata outside normal consumption, for example in a
dead-letter queue or an error table. Normal workers stop retrying it. An operator
can inspect the reason and decide whether to discard it or deliberately redrive it
after fixing the cause. Quarantine itself does not repair the job or execute work.
Preserving quarantine data before removing the original delivery needs a reliable
handoff; broker support or duplicate-safe storage/acknowledgement must be designed.

The agreed baseline is diagnostic plus acknowledgement for confirmed missing jobs.
Bounded redelivery/quarantine is only the more involved alternative being explained.

### Deferred feature record

The user requested that assignment Nice to Have features be documented separately
and implemented only after mandatory requirements are complete, if time allows.
[DLQ feature record](../nice-to-have/dlq.md) preserves the cases and future design
work discussed here. This documentation agreement did not authorize DLQ implementation. The baseline
missing-job rule was subsequently accepted above.

### Assignment clarification: dead-letter queue for poison messages

Verified in the original assignment PDF: Nice to Have lists "Dead letter queue
for poison messages" without prescribing which errors qualify or a redelivery
limit. Quarantine in a dead-letter queue is the mechanism described above.
A persistently missing-job message is one possible candidate, not the only meaning
of poison message. Malformed messages, unusable identifiers, or unsupported message
formats can also be candidates. A transient DB outage is not evidence that a
particular message is poison. An ordinary handler failure uses our job retry policy;
exhausted FAILED state does not automatically imply dead-letter publication.
These examples interpret the brief; this clarification itself did not settle DLQ
scope or missing-job disposition. The baseline disposition was subsequently accepted. Bounded redelivery is one policy, not mandated by
the brief; permanently invalid messages could be quarantined immediately.

## Follow-up: old messages and retry generations

The user proposed treating all deliveries as job-ID prompts, regardless of age:
current committed job state governs acknowledgement or claiming. This is consistent
with database authority. No retry-cycle or delivery-generation discriminator is
needed for lifecycle/attempt safety. An old message may trigger a fresh atomic
claim of a currently PENDING job, including in a later manual-retry cycle. The claim
records the current database cycle and attempt number and gets a fresh token;
no message-owned attempt, payload, or execution budget is reused. New outbox
publication may then be redundant; normal duplicate handling applies.

Clarifications: a read of PENDING does not grant ownership; only confirmed atomic
claim commit does, followed by acknowledgement and execution. The existing
PROCESSING acknowledgement agreement concerns another valid unexpired claim;
expired-claim disposition remains unresolved. Queue priority ordering, including
stale message priority metadata if mutable priorities are introduced, is still to
be designed; this conclusion does not settle ordering semantics.

A generation would be useful if deliveries were commands restricted to a particular
cycle, or carried versioned execution inputs that must match. Our deliveries carry
job IDs and current state authorizes execution, so adding a generation solely to
reject an old prompt adds no required safety here. Protocol-format versioning is
a separate concern.

## Follow-up: a message for PROCESSING with an expired lease

Status: agreed. Acknowledge this delivery after reliably
confirming committed PROCESSING state, even when its lease has expired. Do not
claim it directly, execute it, or consume another attempt. Periodic recovery scans
persisted expired claims independently of queue messages; it finalizes the existing
attempt and transitions to SCHEDULED with the agreed backoff, or FAILED if exhausted.
Scheduler/outbox supplies delivery when another attempt becomes eligible.

Thus valid and expired PROCESSING claims can share a message-disposition rule:
acknowledge the delivery; lifecycle recovery belongs to the existing recovery path.
Expiry permits recovery, not a direct PROCESSING-to-PROCESSING takeover that skips
history finalization, retry delay, or exhaustion policy. A race with recovery is
safe because the resulting SCHEDULED/FAILED state and subsequent publication path
are durable. This relies on recovery eventually running, as already required for
claims whose queue messages were acknowledged immediately after claiming.

Rejected alternative: let the receiving worker invoke the same conditional recovery operation
before acknowledgement. It can reduce detection latency but couples message
consumption to recovery and its contention/error handling. It must preserve normal
backoff/history/budget rules and cannot replace periodic scanning, since an expired
claim may have no remaining message. The user explicitly chose the recovery
mechanism as the sole authority for lease-expiry transitions; message consumption
must not implement opportunistic recovery. This is a responsibility boundary,
not a decision to deploy recovery as a separate service.
DB errors and uncertain claim commits remain separate; observing PROCESSING after
an uncertain own claim does not settle execution authorization under Q4.

## Follow-up: database unavailable during claim or classification

Status: baseline policy agreed. Pause consumption without acknowledging unresolved
messages, return a friendly API error rather than intentionally accepting jobs
without persistence, and periodically check DB recovery on a configurable fixed
interval. Concrete queue/DB mechanics and uncertain-commit protocols remain open.

- Without confirmed claim ownership, do not execute; without reliable classification,
  do not acknowledge. Pause new receives after observing the outage. Already received
  unacknowledged deliveries must remain recoverable through the selected queue's
  reservation/redelivery mechanism; consumers cannot literally freeze the broker.
- Agreed API response: 503 Service Unavailable with a concise retry-later message.
  Do not intentionally enqueue new work without a committed job/outbox transaction.
  A lost commit response is not proof the submission failed: clients should retry
  with the same submission idempotency key. Exact uncertain-write and HTTP contracts
  remain open; do not promise that every error means no job was created.
- Fixed configurable recovery-check interval with bounded connection/query timeouts
  is agreed. Numeric interval and probe placement remain open.
  Infrastructure retries are separate from job attempt accounting; an ambiguous
  claim may already have consumed an attempt if it committed.
- Already-running jobs may have acknowledged messages. A DB outage prevents reliable
  heartbeats/checkpoints/completion; they cannot run indefinitely on stale ownership
  assumptions. Existing lost-ownership stopping rules apply; safe behavior while
  ownership is uncertain follows the agreed [bounded-wait policy](02-worker-crash-recovery.md#agreed-configurable-bounded-wait-during-database-outages):
  pause cooperatively, stop waiting at the configured limit or loss of established
  lease validity, and confirm ownership conditionally before resuming. In-flight
  actions may not be interruptible.
  On reconnection the existing conditional finalization already protects result
  writes: require PROCESSING, matching token, and an unexpired lease. A definitive
  rejection discards the local result; DB errors/uncertain commits do not establish
  rejection. See [clarification](02-worker-crash-recovery.md#clarification-saving-an-in-flight-result-after-a-database-outage).
- Scheduler, publisher, and recovery also depend on DB availability. They retry when
  it returns; detection by one process does not prove every other process is healthy.
  Post-publication queue loss remains Q3, independent of the outage pause policy.

## Follow-up: acknowledgement fails after a confirmed claim

Status: agreed direction proposed by the user. Attempt acknowledgement before
execution. If it fails or its response is uncertain, retry once when the queue
supports safe, straightforward retry of that specific delivery. Keep acknowledgement
calls bounded; exact timeout and broker-specific delivery-handle semantics remain
open. If retry is unsupported or still fails, log the issue and proceed with normal
execution provided current ownership and lease remain valid. Do not block indefinitely,
roll back a committed claim, or consume another attempt because acknowledgement failed.
If waiting has exhausted safe lease validity, do not execute under that expired claim;
only recovery handles expiry. Successful queue acknowledgement is not ownership.

Redelivery is safe: a duplicate seeing PROCESSING cannot claim; terminal/SCHEDULED
states follow existing acknowledgement rules. If it arrives after a later legitimate
transition to PENDING, it may win a fresh normal claim, as already agreed for old
messages. Fresh claims use current DB budget/cycle and a fresh token. It is therefore
not guaranteed the job stays non-PENDING until every old delivery disappears, but
that does not undermine lifecycle safety.

This policy concerns confirmed ownership, not unknown DB commit/classification
outcomes. It does not establish post-publication queue durability (Q3). Concrete
ack retry identifiers, reconnection, and reservation mechanics remain technology work.

## Discussion: where does a lost published message come from again?

Q3: reconciliation safety net and fixed configurable timing agreed; detailed
publication coordination remains open. The queue copy may genuinely be gone,
for example after loss of non-durable queue state or an accidental purge. Exact
loss scenarios depend on queue choice/configuration; ordinary consumption without
acknowledgement is not assumed to destroy a message in the intended protocol.

The durable job still exists as PENDING with its payload in the DB. Because queue
messages are just job-ID prompts, recovery can create a new publication intent and
send a replacement prompt rather than retrieve the original queue message. A
published outbox flag records historical acceptance, not current queue presence.

Chosen approach: periodic reconciliation of long-waiting PENDING jobs, conditionally
rechecking state and recording fresh outbox intent. A slow/backlogged job is not
proof of lost delivery, so this must tolerate duplicates, throttle republication,
and coordinate concurrent scans. It is distinct from expired-PROCESSING recovery
and due-SCHEDULED promotion. Exact responsibility placement and timing are undecided.
Alternative: rely on a queue durability/retention configuration and document the
remaining loss assumption, deferring reconciliation. We chose the safety net;
no application implementation is authorized yet.

### Direction: adaptive timing for PENDING reconciliation

The user favors exploring a safety net and suggests twice average queue wait as an
automatic timing input, explicitly as a direction rather than a finalized policy.
Distinguish stale-age threshold (which PENDING jobs qualify) from scan interval
(how often to check). Example only: threshold 60s, scan every 10s, adds up to roughly
one scan interval before detection absent processing delays. No numbers agreed.

Averages can hide a long tail and mix high/low priority waits. Observed claim waits
exclude messages that never reach a claim; a complete loss or worker outage may
produce no new samples. Repeated publication under backlog does not add capacity
and can amplify load. Any adaptive threshold needs startup/no-sample fallback,
bounds and smoothing; high percentiles could be considered but add measurement
policy and are not proof of loss either. Measure the current PENDING episode, not
original job creation time or execution duration. Exact timestamps/metrics remain open.

Agreed: start with independently configurable fixed stale-age threshold and scan
interval, plus a cooldown against repeated republication of the same PENDING job.
Leave the job PENDING and create fresh outbox intent without consuming an attempt.
Defer adaptive tuning; no numeric values or field names have been selected.

Required coordination to design next (not finalized):
Recheck PENDING atomically, create replacement outbox intent without changing job
state/attempt count, avoid another outstanding intent for the same readiness episode,
and throttle repeated republication using a durable cooldown. Exact coordination,
cooldown timestamp, publication confirmation, batching and priority interaction
need design; these details are not yet an agreed reconciliation protocol. Adaptive tuning is
a possible later improvement, not automatically a new assignment Nice to Have item.

## Proposal: coordinate PENDING reconciliation atomically

Status: presented for discussion; not agreed.

Use one short database transaction per candidate job, serialized with claims and
other reconciliation scans through the job row. Recheck that it is still PENDING,
that its current PENDING episode is old enough, that its durable reconciliation
cooldown has elapsed, and that no outstanding publication intent already exists
for this job. If eligible, insert fresh outbox intent and record the reconciliation
request time atomically. Leave status and attempt count unchanged. Do not hold the
transaction open while talking to the queue.

Measure age from entry into the current PENDING episode, resetting it on every
transition into PENDING; republication does not reset that age. Measure the proposed
cooldown from the committed replacement-intent request, not from scan time or a
successful broker call. A rollback records neither intent nor cooldown. Outstanding
intent suppresses replacement even after cooldown expires: the publisher retries it.
After it is marked published, both age and cooldown conditions still apply.

Claims and scans must serialize their final checks: claim first means no new intent;
reconciliation first may leave a redundant prompt after a later claim, which is safe
under existing DB claim rules. Concurrent scans must not both pass the checks.
The publisher's outstanding-to-published transition and all intent-producing paths
must be included when designing the concrete locking/uniqueness protocol; an
ordinary independent read followed by insert is insufficient. Cross-episode handling
of an older outstanding intent remains to be specified before finalizing schema.

Alternative: an in-memory timer/scan leader is simpler locally but loses cooldown
on restart and does not protect against other processes. A durable transaction
keeps correctness local to persisted state, at the cost of job-row contention and
coordination rules. Exact SQL, field names, clock semantics, and numeric settings
remain open. This proposal does not establish that a stale job's message was lost.

## Agreed decision and reasoning

The user accepted database authority, transactional outbox publication, and atomic
conditional claims. The outbox addresses the database/queue dual-write gap; the
claim addresses competing or repeated deliveries for the current eligible state.
Neither establishes exactly-once external effects. Accepted costs: an outbox table,
a retrying publisher, duplicate messages, and a database claim per delivery.

Subsequent agreements on leases, claim tokens, recovery, and scheduling are
consolidated in the [current system design](../system-design.md). Concrete
technologies, retry generations, priority, and acknowledgements remain open.

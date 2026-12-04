# How do we recover a job when its worker crashes without accepting stale worker updates?

Status: agreed architectural approach. Timing and concrete recovery/retry protocols remain open.

## Why does an atomic claim need recovery?

After a worker claims a job, the persisted status is PROCESSING. If the worker
crashes, leaving that status unchanged forever would prevent another attempt.
An expired lease provides a bounded ownership period and a basis for recovery.

## Agreed approach: leases, heartbeats, and a token per claim

In one atomic claim transaction, an eligible job transitions to PROCESSING and
receives a fresh ownership token and lease expiration. The worker starts executing
only after that transaction commits.

The worker periodically extends its lease using a conditional heartbeat. If it
crashes, heartbeats stop. A recovery process can detect the expired lease and
arrange another eligible attempt under the retry policy.

A 30-second lease with heartbeats every 10 seconds is an illustration, not a
chosen configuration. Timing must account for execution, database delays, and
recovery latency. Use database time consistently for lease eligibility; exact
transaction and clock semantics depend on the database we select.

## Follow-up: where is the token stored, and is a UUID suitable?

Yes: a fresh UUID is suitable as an ownership token for each claim attempt.
Store it on the job row and in the claiming worker's runtime context. Also store
lease_expires_at on the job row. A later claim replaces the token.

The token identifies an attempt, not a worker process and not the logical job.
A process crash loses the runtime token; a restarted worker acquires work normally.
A still-running worker that pauses or disconnects can retain an obsolete token.

## Follow-up: how do we prevent a stale worker from saving results?

Compare ownership within the database write itself. Reading the token, checking
it in Python, and then performing an unconditional update creates a race: ownership
can change between the read and the write.

Conceptual SQL, not implementation-ready database syntax:

```sql
UPDATE jobs
SET status = 'completed', result = :result
WHERE id = :job_id
  AND status = 'processing'
  AND ownership_token = :my_token
  AND lease_expires_at > CURRENT_TIMESTAMP;
```

One affected row means completion was accepted, subject to transaction commit.
Zero affected rows means the worker is not authorized to apply that completion.
Heartbeats, progress, and failure/retry writes need equivalent ownership protection.
An expired owner cannot renew or complete merely because recovery has not run yet.
Database errors are not proof of success; commit uncertainty needs explicit handling.

## Clarification: saving an in-flight result after a database outage

The user correctly identified that existing conditional finalization protects
persisted results after reconnection; no separate takeover mechanism is needed.
Attempt completion through the normal atomic PROCESSING + matching token + unexpired
lease checks, together with attempt finalization. Commit success accepts the result;
a definitive ownership/lease rejection means discard the local result. An unchanged
token alone is insufficient: the lease can expire before recovery runs. Do not
revive or extend expired ownership to save a result. A DB error or uncertain commit
is not a definitive rejection and remains subject to uncertain-write handling.

Recovery alone handles expired claims and may schedule another attempt or mark
FAILED on exhaustion; another owner is not guaranteed. Results rejected by ownership
checks do not undo external actions already performed. This is the previously
accepted external-effect limitation, not a new requirement. This clarification
settles result-write safety, not the precise policy for stopping further handler
steps or retrying persistence while the database remains unavailable.

## Agreed: configurable bounded wait during database outages

Status: agreed behavior. The user requested configurable maximum wait
and database-check interval, suggesting environment configuration or an admin UI.
No numeric values or admin dashboard scope were agreed.

Use environment configuration initially. Illustrative setting names (not finalized):
DB_RETRY_INTERVAL_SECONDS for spacing
reconnection attempts, and DB_OUTAGE_WAIT_SECONDS for the maximum time the current
attempt waits (measured from its first observed DB failure, without resetting on
failed probes). Use bounded DB operation timeouts as well. Worker idle reconnection
can continue after the per-attempt wait ends; this does not terminate the process.

Agreed policy: pause further handler steps at cooperative boundaries
when ownership-dependent DB operations fail, and retry connectivity. Stop the
current attempt cooperatively when its wait budget ends or its last confirmed lease
can no longer safely be relied on, whichever comes first. Neither configuration
extends DB ownership. Concrete conservative local lease-deadline tracking and clock
semantics remain for implementation design; database checks are authoritative.
A connectivity probe alone does not restore ownership: resumption requires valid
conditional ownership/lease verification or renewal. Expired claims cannot be revived.

An action already in flight may not be interruptible; the policy cannot undo it.
If the handler already produced a result, retry persistence only within the same
bounds and existing conditional-finalization rules; ambiguous commit outcomes need
Q4-style reconciliation rather than assuming success or rejection. Stopping locally
does not write FAILED while DB is unavailable: persisted lease recovery remains
exclusively responsible for subsequent rescheduling/exhaustion. Examples of durations
would be illustrations only until lease/heartbeat/timeout values are selected.

Alternative not chosen: continue handler steps while awaiting DB recovery, bounded by known
lease validity. It can preserve useful work through short outages but allows more
external effects/checkpoint gaps while ownership cannot be refreshed. Pausing is
agreed for the initial mock handlers; no absolute interruption guarantee is
proposed. Runtime admin controls would be separate future scope if requested.

## Recovery and stale-worker diagram

```mermaid
sequenceDiagram
    participant A as Worker A
    participant D as Database
    participant R as Recovery process
    participant B as Worker B
    A->>D: Atomic claim: PROCESSING, token A, lease deadline
    D-->>A: Claim committed
    A->>D: Conditional heartbeat with token A and unexpired lease
    D-->>A: Lease extended
    Note over A: Pauses or loses connection<br/>Heartbeats stop
    Note over D: Lease expires
    R->>D: Conditionally recover expired claim
    Note over R,D: Retry policy and publication intent must be coordinated
    B->>D: Claim eligible retry with fresh token B
    D-->>B: Claim committed
    Note over A: Old process resumes
    A->>D: Conditional completion using token A
    D-->>A: Zero rows updated: stale claim rejected
    B->>D: Conditional completion using token B and valid lease
    D-->>B: Completion committed
```

Recovery must itself be atomic and conditional on the claim still being expired,
so it cannot undo a valid concurrent state change. When recovery requires queue
publication, the state change and publication intent must use the agreed outbox
transaction. The default budget is three committed claims. Recovery now uses SCHEDULED with
persisted backoff when budget remains, or FAILED on exhaustion; the due-job
scheduler creates outbox intent atomically with becoming PENDING. See the
[agreed retry transitions](03-retry-policy.md#follow-up-what-should-failure-and-recovery-transitions-look-like).
Exact numeric timing and delivery protocol remain open.

## Follow-up: who handles an expired lease discovered during message consumption?

Agreed: only the recovery mechanism performs lease-expiry transitions. A consumer
reliably confirming PROCESSING acknowledges its delivery regardless of lease expiry,
without execution, direct takeover, attempt consumption, or opportunistic recovery.
Recovery scans independently of queue delivery and follows the existing conditional
history/backoff/exhaustion policy. This boundary does not require a separate service
or process. See the [delivery decision](01-job-source-of-truth.md#follow-up-a-message-for-processing-with-an-expired-lease).

## Follow-up: does a missing heartbeat prove the worker is dead?

No. A pause or network partition can prevent heartbeats while execution continues.
The lease permits recovery; the token rejects writes from a former owner. A worker
that learns it has lost ownership must stop further work as far as practical.
That does not guarantee already-started actions can be interrupted.

## Follow-up: can a valid ownership check make sending an email safe?

It cannot guarantee a single external action. A worker can pass an ownership
check, pause until its lease expires, then resume and send an email after another
worker has taken over. The database check and external action are separate operations.

An external provider that honors a stable idempotency key can deduplicate repeated
requests for the same logical action. The action key must remain stable across
attempts; the ownership token deliberately changes per attempt. Submission
idempotency, external-action idempotency, and claim ownership are distinct concerns.

The assignment uses mock handlers. No real provider integration or exactly-once
external-effect guarantee has been agreed. We subsequently agreed to assume receiving-service idempotency for future real
actions that must not repeat; repeat-tolerant actions may retry. See
[external-action assumptions](04-batch-processing.md#follow-up-what-do-we-assume-about-external-action-idempotency).
No real provider guarantee is implemented by the mocks.

## Alternatives and accepted costs

- No recovery leaves jobs stuck after worker crashes.
- A fixed timeout without heartbeats is simpler, but can expire ownership while a
  healthy, longer-running job is making progress.
- Heartbeat-renewed leases allow bounded recovery while supporting longer work.
  Accepted costs: periodic database writes, timing choices, recovery coordination,
  and conditional ownership checks on all attempt-owned mutations.

Tokens prevent stale database updates; they do not stop all overlapping execution
or provide fencing for external systems. A UUID is an equality token, not an ordered
fencing token an external resource could use to reject older operations.

## Agreed decision and remaining questions

The user accepted renewable leases, heartbeats, fresh per-claim UUID ownership
tokens, and atomic ownership-checked database writes.

Still open: lease/heartbeat intervals, recovery process placement, exact backoff timing, shutdown handling, queue acknowledgements,
concrete uncertain-commit verification mechanics, and external-action guarantees.

## Follow-up: what if the claim commit result is uncertain?

Agreed safety requirement for implementation: a timeout or lost connection does
not prove that the claim transaction committed or rolled back. The database may
have committed and lost its response, or the transaction may not have committed.

Before executing after an uncertain result, verify that the job is currently
PROCESSING under the token generated for this attempted claim and that its lease
is unexpired. If ownership cannot be confirmed, do not execute. Do not treat a
generic PROCESSING status as proof that this worker owns the job. This check does
not replace conditional ownership checks on subsequent writes or guarantee
exactly-once external effects.

The reconciliation behavior below is agreed. Exact DB verification/locking,
serialization with an original transaction still in flight, bounded reconciliation,
and queue reservation/acknowledgement-failure mechanics remain open under Q4/Q1.
Confirmed ownership uses the existing acknowledge-before-handler rule; unresolved
DB errors leave the delivery unacknowledged. Other confirmed states use their
existing disposition rules.

### Clarification: why not simply claim again?

The user asked whether the worker can reclaim after losing the DB claim response.
Yes, the uncertainty is in the worker-to-database transaction, not queue receipt.
A second ordinary conditional claim is safe but does not itself resolve ownership:
if the first claim committed, the job is PROCESSING and the second claim rejects;
if it rolled back and the job is still PENDING, a new committed claim can succeed.
Another worker may have won meanwhile. A rejected second claim does not identify
which case occurred. Never force PROCESSING back to PENDING or increment again to
reclaim an already committed claim; that would bypass ownership/recovery policy.

Agreed reconciliation behavior: retain the UUID
created before the first claim, and reconcile current authoritative state. Matching
PROCESSING/token/unexpired lease confirms the existing claim without charging another
attempt; confirmed PENDING permits a fresh ordinary atomic claim with a fresh token.
The read alone never authorizes execution of PENDING work. If the original transaction
may still be in flight, a PENDING read does not prove rollback; the normal atomic
claim must serialize/recheck and only confirmed ownership permits execution.
Unresolved DB errors mean no execution or acknowledgement. Other confirmed states
use their recorded disposition rules. Exact transaction/locking/verification mechanics,
lease timing and bounded reconciliation remain open; do not claim Q4 fully resolved.

Alternative: abandon the ambiguous execution opportunity and leave the existing
claim, if any, to lease recovery, preserving unclassified deliveries for redelivery.
This is safe but may waste a committed attempt and add recovery/backoff latency.

## Discussion: worker coordination, presence, and statistics

Status: user redirected discussion here to prioritize core architecture over
reconciliation edge cases. The user accepted the architecture below.

Workers pull job-ID prompts from the queue and claim through the shared database.
No central worker manager initially. Each worker process supervises
its own receive/execution and heartbeat tasks. Start with one active job per worker
process; more processes provide parallelism. Heartbeat work must remain schedulable
while a handler runs; blocking handlers require an appropriate execution arrangement.
The concrete runtime/framework remains undecided.

Distinguish job ownership from process presence. Agreed job heartbeats conditionally
renew jobs.lease_expires_at using current ownership token and valid lease. Agreed
process-presence heartbeats upsert a small workers registry in the same relational
database: unique process-start worker ID, started_at, last_seen_at, reported mode
(idle/busy/draining), and optional current job ID. Link the claiming worker ID to
attempt records for diagnostics. Worker identity does not replace the claim token.
Presence heartbeats continue while idle. Stale presence is inferred from last_seen_at;
reported mode/current job can be stale and cannot authorize execution or recovery.
A live process is not proof of a progressing handler. Presence failure and lease
renewal failure have different consequences; existing lease rules remain authoritative.

Agreed health/statistics sources: database lifecycle counts and attempt outcomes for
job statistics; broker-native queue depth for transport backlog; workers registry
for recently seen workers and their reported modes. Queue messages may duplicate,
so queue depth is not the count of logical pending jobs. Report dependency availability
separately from worker presence; no active workers need not mean the API itself is
down. Exact response contract, freshness windows, statistics scope, timing values,
registry cleanup, recovery/scheduler/publisher deployment and shutdown remain open.

Alternative: a central worker manager can push assignments and issue runtime control,
but adds a coordination dependency and manager-failure handling. The proposed pull
architecture already coordinates claims through DB and queue. A registry adds process
visibility and idle-worker detection at the cost of periodic writes and stale records;
job leases alone suffice for job recovery but cannot show idle worker availability.

Agreement: independent pulling workers with local supervision, database job leases,
and a lightweight DB presence registry, without a central assignment manager.
Start with one active job per worker process. Field names and detailed response
contracts remain provisional. No application implementation is authorized.

### Proposal: heartbeat execution within a worker

Status: presented for discussion; not agreed.

Use a supervised asynchronous worker loop for queue/DB I/O and periodic job-lease
and worker-presence heartbeats. Execute one handler at a time in a managed thread,
so synchronous handler work does not block the heartbeat loop. Handlers cooperate
with stop/pause signals and checkpoint between steps. A thread cannot be forcibly
stopped safely; losing ownership prevents further authorized DB writes but cannot
undo an in-flight external action. Existing outage/lease stopping rules still apply.
The supervisor must observe heartbeat-task failures rather than leave execution
running without supervision. Keep DB transactions/sessions scoped to operations;
do not share one mutable session concurrently between handler and heartbeat tasks.

Alternative: fully async handlers are simpler for these sleep/I/O mocks and avoid a
thread, but all handler code must stay nonblocking. A child process offers stronger
local termination and CPU isolation at greater lifecycle/IPC cost. The managed-thread
proposal prioritizes support for ordinary synchronous Python handlers. Runtime and
library choice, exact timing values, and shutdown details remain open.

### Clarification: why support synchronous handlers?

No execution arrangement agreed. Synchronous handlers mainly offer compatibility
with blocking SDKs/clients and existing ordinary Python functions, plus familiar
sequential control flow. Putting them in a managed thread prevents their blocking
I/O from directly blocking the supervisor event loop. Threads do not themselves
make work faster, guarantee handler progress, provide safe forced cancellation,
or solve CPU-heavy execution; process-based execution can be considered if needed.
Async handlers also express sequential steps clearly using await. Their requirement
is that awaited operations yield and blocking work stays off the event loop.

For this assignment's mock sleep/I/O handlers, all-async is a reasonable simpler
default: no demonstrated blocking integration currently justifies a dedicated
handler thread. The earlier managed-thread recommendation prioritized hypothetical
future compatibility too heavily. Future isolated blocking calls can be offloaded
when actually needed without committing every handler to synchronous execution.
Awaiting user choice after this explanation; neither option accepted yet.

### Agreement: all-async worker execution

The user selected all-async supervision, heartbeat tasks, and handlers. The mock
sleep/I/O workloads do not justify dedicated handler threads. Handlers and I/O
operations must yield appropriately so they do not block heartbeats. Keep one
active job per worker process; async enables concurrent housekeeping. Observe
heartbeat-task failures and use separate operation-scoped DB sessions for concurrent
tasks. Specific runtime libraries and timing remain open.

Accepted trade-off: blocking calls or CPU-heavy code can stall the event loop.
Use async operations initially; consider targeted thread offload for a concrete
blocking integration, or process execution for isolation/CPU workloads. Threads
would ease synchronous-code reuse but introduce coordination and cannot safely be
force-killed. Processes offer stronger isolation at greater lifecycle/IPC cost.
This agreement supersedes the earlier managed-thread recommendation. Async stopping
remains cooperative and cannot undo external effects. No implementation authorized.

### Agreement: heartbeat and lease timing defaults

Status: explicitly accepted by the user; configurable starting defaults, not measured production tuning.

Agreed independently configurable defaults: job lease 30 seconds, active-job
renewal every 10 seconds, worker-presence report every 10 seconds, presence stale
at age >= 30 seconds, expired-job recovery scan every 5 seconds. A successful job
renewal sets the deadline to DB time plus the lease duration; it does not accumulate
30 seconds on the previous deadline. Presence staleness affects visibility only;
recovery checks the individual job lease. Numeric timing does not change the already
agreed conditional ownership and outage rules. DB calls must be bounded to leave
renewal margin; exact timeout settings and clock tracking remain open.

A crash immediately after a committed renewal leaves up to roughly 30 seconds
until expiry, then up to roughly 5 seconds until a recovery scan under normal
scheduling. This is not a bound during outages/load. Recovery then schedules the
already agreed 30/60-second backoff when budget remains, followed by scheduler,
publication and queue delays. A lease is not a maximum handler runtime; healthy
renewals support longer work. Short jobs may complete before their first renewal.

Trade-off: shorter periods/deadlines improve failure visibility and recovery latency
but add DB writes and sensitivity to stalls; longer ones tolerate pauses better but
delay recovery. Presence and lease timing remain independent despite matching
proposed defaults. No benchmark establishes these as optimal.

### Agreement: health and statistics response

Status: explicitly accepted by the user. GET /health is a diagnostic summary;
GET /health/live is a lightweight API liveness check with no DB/broker queries.
Separate liveness prevents dependency or worker outages being confused with a
reason to restart the API. No additional readiness endpoint proposed initially.

Agreed /health sections:
- Summary: checked_at, status healthy/degraded/unavailable, and reason codes.
- Dependencies: bounded DB and broker checks, each reporting up/down/unknown.
  Connectivity is evidence from the API process, not end-to-end processing proof.
- Workers: recently seen total and reported idle/busy/draining counts, using the
  agreed 30s freshness threshold; stale rows excluded from these counts. No list of
  all historical stale processes initially. Zero fresh idle/busy workers means
  degraded processing capacity, even if the API can persist submissions.
- Jobs: DB current counts across all six lifecycle statuses; these are current job
  summaries, not lifetime execution totals. Manual retry can move FAILED to PENDING.
- Queue: broker ready-message count if supported, named as such; unavailable or
  unsupported values are null with explanation, not zero. Duplicates mean queue
  count differs from logical PENDING jobs. Concrete broker metrics await selection.
- Publication: count of outstanding outbox intents, showing durable publication
  backlog before prompts reach the broker.

Agreed status mapping: 503/unavailable for failed or indeterminate required
DB/broker health checks; otherwise 200/degraded for no fresh idle/busy workers or
failed statistics collection; otherwise 200/healthy. Each section exposes unknown
values explicitly. Queue outage can still permit durable submission via the outbox;
health status describes overall dependency availability, not submission admission.
No backlog-size alarm thresholds or handler-error-rate health criteria initially.
One failed mock webhook must not make system health fail.

Perform only bounded, read-only checks; no test jobs or repair actions. Statistics
are approximate observations across sources, not one global atomic snapshot.
DB counts can be gathered consistently in one query; source sampling differs.
Keep attempt-rate/latency analytics deferred until a window and metric contract are
chosen. Direct queries are simpler initially; aggregation cost may later warrant
caching or a separate metrics endpoint. Exact response names and timeout values
remain to be finalized. No implementation authorized.

### Agreement: placement of background responsibilities

Status: explicitly accepted by the user.

Use three application process roles from one codebase/image: API, execution worker,
and maintenance. Compose starts one maintenance process alongside API and worker;
DB and broker are additional infrastructure. Maintenance runs supervised independent
async loops for outbox publication, due-job scheduling, expired-lease recovery, and
PENDING reconciliation once its parked protocol is settled. No central assignment
manager: workers still pull prompts and claim directly in DB.

Separate placement keeps HTTP scaling/restarts and handler execution independent
of durable-work housekeeping. One maintenance process initially avoids leader-election
machinery, accepting a single-process availability bottleneck. Restart restores
progress from persisted state; it does not guarantee uninterrupted operation. Do not
scale maintenance replicas until coordination for each loop is explicitly designed.
Existing conditional transitions and duplicate-safe claims remain necessary even
with one maintenance instance. API/worker role scaling does not multiply these loops.

Loops must not run as a sequential pipeline: an unavailable broker must not block
scheduler/recovery work that can still use DB. Bounded expected dependency failures
are logged/retried; unexpected loop termination must be observed and trigger a visible
failure/process restart rather than silent partial maintenance. Exact retry timings,
shutdown behavior, startup command names and maintenance-specific health signals
remain open. The current agreed /health does not prove maintenance progress; adding
maintenance presence/backlog-age checks would require a follow-up agreement.

Alternatives: embedding loops in every worker saves a process but couples recovery
and publishing to handler-worker lifecycle and multiplies scans/coordination on scale;
embedding in API couples HTTP lifecycle to background ownership. Separate process
per responsibility gives stronger isolation/independent scaling at more deployment
and supervision cost than this assignment currently needs.

### Scope check: is maintenance visibility required by the assignment?

Checked the original nine-page PDF after the user asked. Page 3 requests “Health
check with queue statistics”; page 7 lists “Health endpoint with queue stats” as
Should Have. Page 5 describes worker crash recovery and suggests heartbeats, job
timeouts, visibility timeouts or background monitors; page 6 lists recovery as
Should Have. These require/explain job recovery behavior, not monitoring the monitor.
No requirement specifies maintenance-process registration, loop heartbeat/progress
reporting, or a maintenance health section. Such monitoring is a useful operational
extension of our chosen placement, not a necessary inference from the brief.
The already agreed worker registry and richer health contract also exceed the
brief's stated minimum; they remain agreed unless explicitly revised.

Recommendation: defer additional maintenance visibility to more-time improvements,
retain supervised loops/logging and restart behavior already agreed, and move to
core technology/priority decisions. This is a recommendation awaiting input, not
an agreed scope change. Existing health cannot prove maintenance progress.

User explicitly agreed to defer additional maintenance visibility after the PDF
scope check, and redirected the next topic to priority before technology selection.
Existing worker registry/health and maintenance supervision agreements remain intact.


## Spec 01 protocol acceptance and implementation (2026-12-03)

User accepted D1–D9 and the proposed real HTTP/persistence/transport seams and
requested implementation, superseding historical unaccepted-protocol statements
for this milestone. Claim/renew/complete and reconciliation share job-row locking and post-lock wall-clock sampling. Monotonic local budgets, conditional renewal after outages and bounded drain are implemented; expired-lease recovery remains spec 04. Reconciliation retains the attempted token and serializes with an in-flight COMMIT.
See [concrete protocols](../specs/01-submit-and-complete.md#implementation-authorization-and-concrete-protocols-2026-12-03)
for defaults/interfaces and [current system design](../system-design.md#spec-01-implementation-and-accepted-protocols).
Later feature implementation remains outside this acceptance.

## Spec 04 planning draft (2026-12-03)

[Spec 04](../specs/04-recover-safely-from-failures.md) now proposes concrete recovery
selection/serialization, safe error summaries, configuration, renewal reconciliation,
supervision/drain and verification controls. D1–D6 remain unaccepted; no implementation
is authorized. Review D1 first: bounded expiry-ordered candidate scan, retaining each
observed token, followed by separate job-locked transactions and post-lock DB time.
This avoids holding a batch through one commit at the cost of extra round trips;
stale candidates confer no right to change a renewed or later claim. Existing spec
01 timing/ownership and spec 02 retry agreements remain authoritative.

## Spec 04 implementation authorization and resolution (2026-12-03)

The user’s direct implementation request supersedes the draft review-only handoff
above. D1–D6 and the documented verification scope are authorized. Recovery selects
bounded expiry/id-ordered id/token hints, then rechecks each in its own transaction
under the job lock and post-lock DB wall time. Exact unresolved history and summary
transition together; no attempt refund/increment or immediate publication intent.
This keeps locks short, accepting extra round trips and load-dependent latency.

Recovery is the third independent supervised maintenance loop (default 5s), so
publisher reconnect cannot stall DB-only work. Missing history or unexpected task
failure fails the whole role visibly. Renewal ambiguity now pauses readiness and
uses original-token locked reconciliation before progression; connectivity alone
cannot prove ownership. Existing conservative monotonic leases and bounded drain
remain, with heartbeat + DB timeout validation and a stop recheck before receive.
See spec 04 for checks and finite coverage; monitoring the monitor, HA, PENDING
repair and exactly-once effects remain outside scope.


## Spec 06 operational implementation resolution — 2026-12-03

The user requested implementation and explicitly approved D1–D6 plus expanded
real-service/process/log/wire-fault seams. Concrete configuration and protocols
are now implemented; see [spec 06](../specs/06-operate-and-submit-the-system.md)
for final evidence and limits. Renewal and pre-receive availability stay separate
from presence. One supervised writer serializes periodic/mode-triggered reports;
confirm DB time before each UPSERT and accept only a newer sample, so an uncertain
older server-side write cannot overwrite later mode. Preserve started_at and stale
rows/history. Socket-close before query cancellation keeps best-effort reporting
inside drain; idle exit permits up to 0.2s within that existing deadline.

Follow the [exact API model](09-api-contract.md#health): fresh idle/busy/draining
counts, without the older prose's extra total; clients may derive totals. Report
interval defaults 10s and staleness 30s (strict age < threshold), validated separately
from ownership. A single five-second collection per API process shares one transient
probe child, with read-only DB/passive queue reads and no historical cache. Kill/reap
isolates client cancellation cleanup; hold the slot until reaping, returning unknown
promptly to cleanup callers. README/API topic define exact reason vocabulary and
1s SQL/lock, 2s connect/broker-envelope and 1s passive/close limits. Driver and OS
scheduling limits, stale reports and independent observation times remain explicit.

Liveness alone probes the API container. Broker outage does not reject a DB/outbox
submission. Application role logs are contextual JSON; server/client/service output
is separately documented. Maintenance-progress monitoring, history retention/deletion,
PENDING repair and real external-effect idempotency remain deferred.

# Open Design Questions

## API contract agreed; implementation follow-ups open

User accepted all six assignment APIs and input/output schemas together. See
[agreed contract](design-questions/09-api-contract.md). Routes, models, pagination,
cancellation, retry, errors, health and extended S12 comparison/normalization and
lifetime key bindings and original-schedule column are resolved. Atomic concurrency, concrete
request-size limits, DB clock/query details and health probe mechanics remain open.
The assignment-plan resume pointer controls discussion order.

A central register of important unresolved questions discovered during design.
Detailed explanations and follow-ups stay in their topic documents; this register
helps us revisit them without losing track. An entry is not an agreed design.

Review this register when finishing a topic, choosing technologies, and before
implementation/review. Resolve an entry only after agreement; retain its ID and
link to the recorded decision instead of deleting it. Distinguish required design
questions from optional improvements.

## Q1. What happens to a queue message when its job cannot be claimed?

Status: partially agreed. Acknowledge after confirmed successful claim commit,
before handler execution, relying on database lease recovery and scheduler/outbox
for retries when budget remains. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-when-to-acknowledge-a-successfully-claimed-message).
Also agreed: acknowledge a message confirmed from committed authoritative DB state
as PROCESSING regardless of lease expiry, without execution or attempt
consumption. A rejected claim alone does not establish that state. See the
[decision](design-questions/01-job-source-of-truth.md#follow-up-a-message-for-processing-with-an-expired-lease).
Only recovery handles lease expiry; consumers do not opportunistically recover.
Acknowledgement failure after confirmed claim: retry once where safely supported,
with bounded calls; otherwise log and proceed under valid ownership/lease. Success
is not required for execution. See [decision](design-questions/01-job-source-of-truth.md#follow-up-acknowledgement-fails-after-a-confirmed-claim).
Concrete DB/queue mechanics remain open before implementation.

Discovered while discussing delayed retries and worker crash recovery:

- A received message may be removed, reserved, or redelivered depending on the
  queue and acknowledgement protocol. Receiving it does not establish its fate.
- Recovery can arrange a new publication while an old message still exists.
  Multiple messages may therefore reference the same database job.
- Atomic claims protect eligibility but do not specify how to dispose of messages
  when claiming fails.

Decide acknowledgement, deferral, and redelivery behavior for each case:

- Job is SCHEDULED: acknowledgement agreed, including overdue SCHEDULED jobs;
  scheduler/outbox supplies fresh delivery. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-a-message-for-a-scheduled-job).
- PENDING with future available_at: resolved by making PENDING establish time
  eligibility. Workers do not recheck the timestamp; use the normal claim path.
  Earlier repair proposal superseded. See the [agreement](design-questions/01-job-source-of-truth.md#follow-up-pending-establishes-time-eligibility).
- Job is PROCESSING, including expired leases: acknowledgement agreed above; lease-expiry transitions belong exclusively to recovery. Exact classification mechanics remain open.
- Job is COMPLETED, CANCELLED, or terminally FAILED: acknowledge the specific
  received delivery once reliably confirmed from committed authoritative DB state,
  without execution/attempt consumption. Concurrent manual retry creates fresh
  outbox intent; never purge by job ID. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-messages-for-terminal-job-states).
- Missing job: agreed diagnostic logging plus acknowledgement of only the received
  delivery after a successful authoritative lookup reliably confirms absence. No
  execution, placeholder, or attempt consumption. DB errors/stale negatives are
  insufficient. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-a-message-references-a-missing-job).
- Old messages: job-ID prompts may claim current PENDING work, including a later
  retry cycle, through the normal atomic claim. No cycle/delivery generation is
  needed for lifecycle safety. See [reasoning](design-questions/01-job-source-of-truth.md#follow-up-old-messages-and-retry-generations).
- DB unavailable during claim/classification: baseline agreed; pause new receives,
  preserve unresolved deliveries unacknowledged/recoverable, and retry DB access at
  a configurable fixed interval with bounded timeouts. API returns friendly 503
  when persistence cannot be confirmed; uncertain submission retries reuse the
  idempotency key. See [decision](design-questions/01-job-source-of-truth.md#follow-up-database-unavailable-during-claim-or-classification).
- Uncertain claim commit: safety requirement agreed under Q4; concrete protocol open.

For each action, identify what guarantees future delivery if work remains, and
avoid both losing eligible work and repeatedly redelivering unusable messages.
Cycle/delivery generation is unnecessary for the current job-ID prompt contract;
protocol-format versioning and priority ordering remain separate concerns.

Related: [queue responsibility](design-questions/01-job-source-of-truth.md),
[worker recovery](design-questions/02-worker-crash-recovery.md),
[retry policy](design-questions/03-retry-policy.md).

## Q2. Should delayed retries and initially scheduled jobs share one scheduling path?

Status: shared path agreed. Concrete scheduler mechanics remain open.

Recovery sets SCHEDULED with a future available_at when attempts remain; initially
scheduled jobs use the same waiting state. A scheduler atomically changes due jobs
to PENDING and inserts outbox records. Handler failures can share this path too.
Recovery delay is measured from its persisted recovery transition. Exhausted jobs
become FAILED without automatic republication.

A timestamp is an earliest start, not a guarantee. Recovery and scheduling are
responsibilities; separate deployed services are not implied. Still open: database clock semantics,
polling/deployment, and concurrent selection/locking details. Retry defaults of
30s/60s without jitter are agreed; jitter is deferred. Queue
acknowledgement remains Q1 and is not resolved by choosing this scheduling path.

Related: [retry transitions](design-questions/03-retry-policy.md#follow-up-what-should-failure-and-recovery-transitions-look-like).

## Q3. What recovers delivery lost after the outbox record is marked published?

Status: reconciliation safety net agreed, with independently configurable fixed
stale-age threshold, scan interval, and republication cooldown. Adaptive timing is
deferred. Leave jobs PENDING and create fresh outbox intent without consuming attempts.
Detailed durable coordination and queue durability configuration remain open.
D1 agreed: local restart persistence is preferred, with an explicitly acceptable
fallback to ephemeral transport if best fitting; DB/outbox/reconciliation repairs
lost prompts, with delay and duplicates. No broker HA or host-failure zero-loss
requirement. D2 agreed: intended transport acceptance must be confirmed before
marking outbox published; local send alone is insufficient, but no universal
per-message fsync/replication is required. Failure/uncertainty retains intent for
retry. D3 agreed: no intentional waiting-prompt TTL or idle-queue expiry/deletion;
no unlimited-storage guarantee. Mandatory product limits require review. Exact
confirmation/routing mechanics remain open. D4 agreed: no intentional overflow
loss; prefer rejection/backpressure with bounded publication waits and outbox retry
on failure/uncertainty. No numerical capacity target/new admission policy; backlog
can grow. D5 agreed: unresolved deliveries remain unacknowledged; transport restores them after
a configurable period (earlier detected-disconnect recovery allowed). Prefer built-in
recovery, with actual mechanism/settings to verify. Redelivery still requires normal
DB claim/classification; no PROCESSING takeover. RabbitMQ returned-priority exception
was explicitly accepted later. See [queue discussion](design-questions/06-queue-technology.md#d1-agreement-preferred-restart-persistence-with-ephemeral-fallback).

The outbox preserves publication intent until successful publication. It does not
by itself repair a queue message lost after publication was acknowledged and the
outbox record marked published. Reconciliation addresses this gap by arranging new
job-ID prompts from persisted PENDING work. Still design current-PENDING age tracking,
cooldown semantics, atomic rechecks/concurrent scans, outstanding-intent suppression,
batching, priority interaction, placement, and numeric settings; do not mark Q3 fully
resolved. Queue durability/retention assumptions remain for technology selection.

Related: [outbox guarantees](design-questions/01-job-source-of-truth.md#follow-up-how-do-we-close-the-two-write-failure-gap).

## Q4. What should a worker do if it cannot tell whether its claim committed?

Status: reconciliation behavior agreed; DB/queue mechanics remain open.

A timeout or connection loss can leave the worker uncertain whether it owns the
job. An error proves neither commit nor rollback. Implementation must verify current
ownership before executing after an uncertain claim: the job must be PROCESSING
with this attempted claim's token and an unexpired lease. If ownership cannot be
confirmed, do not execute. Retain the pre-generated claim token to recognize a
committed own claim without another attempt charge. PENDING permits a fresh normal
atomic claim with a fresh token. Repeating the conditional claim is safe, but
rejection alone is not proof of ownership. Confirmed ownership follows normal
acknowledgement/execution; unresolved DB errors remain unacknowledged. Other confirmed
states use existing disposition rules. Exact DB verification/serialization with an
in-flight transaction, bounded reconciliation, and queue reservation/ack failure
mechanics remain to be designed.
See the [recorded requirement](design-questions/02-worker-crash-recovery.md#follow-up-what-if-the-claim-commit-result-is-uncertain).

Related: [conditional writes](design-questions/02-worker-crash-recovery.md#follow-up-how-do-we-prevent-a-stale-worker-from-saving-results).

## Current priority: worker coordination and observability

User redirected discussion to core worker topology, heartbeat reporting, worker
presence, and health/statistics before further delivery edge cases. Independent
pull workers, one active job per process, local supervision, a DB presence registry,
and the statistics sources are agreed. All-async supervision/heartbeats/handlers are agreed. Heartbeat/lease timing defaults are agreed: 30s lease, 10s renewal/presence, 30s
presence staleness, 5s recovery scan. Health contract agreed: separate API liveness
and diagnostic summary, dependency/worker/job/queue/outbox sections, 503 for failed
or unknown required dependencies and 200 degraded for missing capacity/statistics.
Exact fields/timeouts and broker metric support remain open. Placement agreed:
one maintenance process runs supervised independent publisher/scheduler/recovery
loops; reconciliation joins once designed. Maintenance visibility remains open:
current health does not establish maintenance progress. Additional monitoring is
now explicitly deferred. Current discussion: [priority](design-questions/05-priority.md)
before technology selection; non-preemptive pickup agreed, descending-priority
outbox publication directed without faster polling. Priority-aware dequeue among available prompts and normal publication delay are
now agreed; no global ordering across unpublished DB work. Concrete mechanism,
prefetch/reservations and equal-priority ties remain open. User redirected to
[verified queue comparison](design-questions/06-queue-technology.md). No technology
selected: RabbitMQ strict quorum priorities have a returned-message exception;
BullMQ needs separation of transport completion/locks from DB lifecycle. Strict
priority across redelivery remains a compatibility question, not an accepted exception.
Latest user direction: consolidate [queue requirements](system-design.md#queue-technology-selection-requirements)
before comparing non-streaming alternatives. QT1–QT10 concern the complete solution;
one physical queue and native priority support are not mandatory.
See [discussion](design-questions/02-worker-crash-recovery.md#discussion-worker-coordination-presence-and-statistics).
Q3 detailed coordination remains parked and unagreed.

## Topic follow-ups still open

The topic documents remain authoritative for their full lists. In particular:

- [Retry policy](design-questions/03-retry-policy.md): database clock semantics, exact attempt-history schema/retention and API presentation, with current-job/manual-retry HTTP responses and error shape now agreed in the API contract; historical attempt exposure remains separate. Job finished_at and attempt outcome_recorded_at semantics are agreed. Automatic-retry error-summary behavior is agreed. Manual-retry summary resets and current-cycle started_at semantics are agreed. Expected-cycle checks and 409 Conflict on stale/ineligible requests are agreed. Manual-retry cycles preserve stored max_attempts (initially 3). Separate job_attempts storage and preservation are agreed.
- [Batch processing](design-questions/04-batch-processing.md): 1–10 opaque JSON-value items, summary result and checkpoint-derived progress response now agreed in the API contract. Concrete size limits, checkpoint history snapshots and future real action-key scope remain open. Sequential checkpoint resumption stands.
- [Worker recovery](design-questions/02-worker-crash-recovery.md): outage pause and
  bounded wait agreed (configured wait versus established lease validity, earlier
  wins; conditional ownership confirmation before resume). Environment configuration
  initially; names/values, bounded DB timeouts, local lease tracking, recovery placement, shutdown, and external-action details remain open.
- [Assignment plan](assignment-plan.md#open-questions-for-the-next-discussion):
  technology selection, priority, cancellation races, submission idempotency,
  feature scope, and agreed behavioral test seams.

## Assignment Nice to Have backlog

Implement only after mandatory requirements are complete, if time allows. Dedicated
feature records live in `nice-to-have/`; document relevant cases as encountered.

- [Dead-letter queue for poison messages](nice-to-have/dlq.md): candidate cases,
  redelivery/quarantine policy, reliable handoff, inspection/redrive, and verification.
  Deferred feature; baseline confirmed-missing-job logging/acknowledgement is agreed under Q1.

## Deferred improvements to revisit

Adaptive PENDING reconciliation timing (for example twice observed average queue
wait) is deferred; use fixed configurable timing first. Future tuning needs sample
quality, priority-aware measurement, startup fallback, bounds, and smoothing. See
[reasoning](design-questions/01-job-source-of-truth.md#direction-adaptive-timing-for-pending-reconciliation).


Jitter is deferred for later addition. The initial configurable retry delays are
30 seconds then 60 seconds without randomness. Distribution and bounds will be
designed when jitter is added; synchronized retry bursts are an accepted initial cost.

Reducing the claim-to-handler crash window is a known improvement opportunity,
not an unresolved attempt-accounting decision. Counting committed claims is agreed.
See the [accepted gap and possible refinements](design-questions/03-retry-policy.md#known-gap-an-attempt-can-be-consumed-before-handler-execution).

## Priority fairness follow-up

User explicitly deferred aging after discussing starvation. Strict base priority
remains initial scope, accepting possible starvation. Fairness rules/mechanism are
future work, not a blocker to priority selection. See [discussion](design-questions/05-priority.md#discussion-starvation-and-priority-aging).

Deferred feature: [priority aging](nice-to-have/priority-aging.md), explicitly parked
by the user; mandatory requirements take priority.

Candidate enhancement: [configurable scheduling policy UI](nice-to-have/scheduling-policy-ui.md). User expressed interest; implementation scope remains unagreed. Initial retry policy is now agreed: retain original priority without boost. UI ideas are centralized in [UI backlog](ui-ideas.md) for frontend planning.


## Queue-selection criteria progress

D1–D5 and O1 are agreed in [queue topic](design-questions/06-queue-technology.md).
O1 precise ready depth counts available prompt copies across all priority queues,
excluding reservations; duplicates count, unknown/partial totals are null with reason.
Outbox count is intent rows; DB status counts are logical jobs. No additional
transport metrics required initially; exact product probes remain for selection.
P1 agreed: application integer priorities 1–3, default 1 (lowest); mapping remains
open. P2 agreed: built-in FIFO where provided, without exceptional-path restoration
or guaranteed tie order; no original-age advantage for retry. P3 capacity gate/selection scope agreed: one receive only at idle execution
capacity; no waiting buffer or receives while busy/DB-paused/draining. Ordering is
at transport selection/reservation, not concurrent DB commit/start/completion.
P4 agreed: returned and fresh selectable prompts both obey QT2, without redelivery
boost/priority exception. P5 agreed: outbox priority DESC, intent creation time ASC,
stable intent ID, before bounded batch selection. PF1 refined verification scope agreed: six required areas plus necessary focused
protocol checks, no numerical target/load project; seams open and no checks run. See
[priority topic](design-questions/05-priority.md#p5-agreement-outbox-equal-priority-tie-break).
Technology, mapping, exact receive/redelivery mechanics remain open; cross-priority
redelivery semantics are agreed, not a license for a native transport exception.


Current comparison: [complete non-streaming candidates](design-questions/06-queue-technology.md#current-non-streaming-comparison-after-criteria-agreement).
RabbitMQ native ordering conflict retained; BullMQ pinned recovery not established;
Redis multiple lists require atomic selection/reservation and custom recovery;
beanstalkd is a new promising native candidate, not selected. Empty unreferenced
beanstalkd tube deletion/recreation narrow D3 exception now explicitly accepted:
empty unreferenced definitions may disappear/recreate without losing waiting prompts.
RabbitMQ's one identified semantic conflict is QT2/P4, not proof of nine other passes;
complete settings/client/protocol still need validation. No technology/order exception
agreed.
Client release/dependency verification and resource-pressure recovery remain open.


User now favors investigating RabbitMQ first (routing/setup/learning reasons), without
final selection or relaxation of strict priority. Sequential priority-queue scans and
AMQP transactions do not establish atomic highest selection. Returned-prompt
normalization is an unaccepted research direction and conflicts with literal
priority-at-reservation scope unless explicitly refined; see
[direction](design-questions/06-queue-technology.md#user-direction-prioritize-rabbitmq-evaluation).


## Current selection agreement (supersedes historical strict-return/open-selection entries)

RabbitMQ explicitly selected with native returned-message priority exception; prior
P4 unconditional strict-return requirement superseded. Fresh-priority, capacity gate,
DB authority/claims/leases, outbox and retries stand. No frequency/duration bound;
user's sub-percent/up-to-1% expectation is unmeasured. T1 starting topology explicitly agreed: one local node, one durable shared quorum
work queue for all priorities/workers, retained volume; configuration tuning later,
no HA. Versions/client/config, concrete delivery protocol and final verification
mapping remain open. See
[agreement](design-questions/06-queue-technology.md#agreement-rabbitmq-with-returned-message-priority-exception).


Fresh-session handoff: user requested documentation and will resume in a new session.
Next planned question is pinned RabbitMQ version/Python client choice; no new proposal
awaiting agreement this turn. Existing 4.4.1/aio-pika 10.2.3 research is not an accepted
pin. Finish essential settings and coherent protocol, including incomplete PENDING
reconciliation mechanics, then requirement-to-verification table. No tests run or
application implementation authorized. Resume pointer is authoritative for order.

## Database and API stack selection

PostgreSQL and FastAPI with Pydantic explicitly selected. Product/framework choice
is resolved; versions, database driver/ORM, migrations, schema/locking/clock semantics
and exact API/model/validation contracts remain open. See [stack topic](design-questions/07-database-and-api-stack.md).

Latest stack agreement supersedes the unresolved ORM/release-policy entries above:
latest stable compatible releases, verified/pinned at setup; direct database driver
with SQL and no ORM, behind a stable persistence module interface for callers/tests.
Particular driver, numeric pins, migrations and exact interfaces remain open.
User now prioritizes [four-table schema design](design-questions/08-database-schema.md);
queue protocol follow-ups are parked. S1 jobs UUID identity is proposed, not agreed.

Schema S1 resolved: UUID jobs.id accepted, generated before submission transaction;
variant open. S2 proposed, not agreed: jobs.type text with CHECK for email/webhook/
report/batch and matching input validation. See [schema topic](design-questions/08-database-schema.md).

Schema S2 resolved: jobs.type text with CHECK for email/webhook/report/batch and
matching Pydantic validation accepted. S3 proposed, not agreed: non-null JSONB
payload with type-specific Pydantic validation; detailed shapes remain open.

Schema S3 resolved: non-null JSONB payload and type-specific Pydantic validation
accepted; checked assignment page 4 explicitly requires JSON payload and JSON
results, without requiring PostgreSQL json over jsonb. Detailed shapes/extra DB
checks and concrete result storage/nullability remain open.

Schema S4 resolved: nullable JSONB result accepted, SQL NULL until success, atomic
completion write and manual-retry clearing. S5 proposed, not agreed: non-null text
status with CHECK for six lowercase lifecycle values; no default. Existing conditional
transitions still enforce lifecycle/ownership. See [schema topic](design-questions/08-database-schema.md).

Schema S5 resolved: non-null text/CHECK status, matching application values and no
default accepted. S6 proposed: jobs.priority non-null integer DEFAULT 1 with CHECK
1–3; priority behavior/default/range already agreed, physical representation awaits
input. No queue mapping/index change proposed.

Schema S6 resolved: priority INTEGER NOT NULL DEFAULT 1, CHECK 1–3 accepted.
S7 proposed: attempts/max_attempts integer defaults 0/3, CHECK max_attempts > 0 and
0 <= attempts <= max_attempts. Current-cycle committed-claim accounting stands;
no new public configurability or alternate retry budget proposed.

S7 remains unagreed: user prefers config/env for max attempts. Distinguish policy
source from persisted snapshot; live-setting change behavior/process consistency
and assignment page 4 current/max-attempt tracking need explicit resolution.
See schema S7 follow-up; no column removal or snapshot agreement inferred.

S7 partial resolution: user accepted keeping max_attempts on the job for assignment
compliance. Configured-default snapshot behavior, counter types/constraints and
manual-retry snapshot handling remain open; earlier remove-versus-retain question
is resolved. Brief names the model property, not literally a physical SQL column.

S7 snapshot semantics resolved: global default (initially 3) copied into each job
at submission; changes affect new jobs, existing jobs retain stored budget used by
claim/failure/recovery. Counter types/constraints and manual-retry budget handling
remain open. Refined pending column proposal supplies max_attempts explicitly from
configuration, with no DB default, rather than the earlier DEFAULT 3 proposal.

S7 counter schema resolved: attempts INTEGER NOT NULL DEFAULT 0; max_attempts
INTEGER NOT NULL with no DB default; CHECK max_attempts > 0 and attempts BETWEEN
0 AND max_attempts. S8 proposed: preserve stored max_attempts on manual retry while
resetting attempts. Refreshing from current config is the alternative, not agreed;
earlier fresh-three-attempt wording needs synchronization after resolution.

S8 resolved: manual retry preserves stored max_attempts and resets attempts; prior
refresh question closed and retry-policy wording synchronized. S9 proposed: retry_cycle
INTEGER NOT NULL DEFAULT 1 CHECK >= 1, implementing existing agreed cycle behavior.

S9 resolved: retry_cycle INTEGER NOT NULL DEFAULT 1 CHECK >= 1 accepted.
S10 proposed: nullable UUID ownership_token and TIMESTAMPTZ lease_expires_at, both
present exactly for processing and cleared on exit; expired processing retains
fields until recovery. Types/clearing/cross-field constraint await input.

S10 resolved: nullable UUID token and TIMESTAMPTZ expiry, processing-only pair,
clear on exit; expired processing retains fields until recovery. User requested
a full schema overview; [draft tables](design-questions/08-database-schema.md#full-schema-overview--draft-not-blanket-agreement)
include explicit proposed physical schemas for attempts/outbox/workers and remaining
jobs fields. No blanket agreement; reconciliation/idempotency/retention gaps remain.

S11 resolved: four table layouts accepted, with job_attempts.outcome CHECK for
completed/failed/lease_expired (SQL NULL unresolved), plus composite uniqueness
(job_id, retry_cycle, attempt_number). This supersedes draft status of overview
columns, not its explicit unresolved gaps. Next planned topic: conflicting submissions
using the same idempotency key; no proposal presented yet.

S12 clarification: client supplies/reuses submission key for the same logical work;
new work needs a new key. Different-work reuse is misuse, but conflict response is
unagreed. Brief requires existing job on repeated key; do not silently replace that
with 409 or add fingerprint storage. See schema S12 discussion.

S12 latest correction supersedes literal-return-for-mismatches revision: user never
intended to remove conflict handling. Same key/matching submission returns existing
job; same key/different payload =>409 explanatory error, no new/mutated work, retain
keys >=24h. Exact response replay is not implied by returning existing job. Scope
beyond payload, equality/normalization, durable comparison storage, concurrency,
validation ordering and reuse remain open. Next question is comparison scope.

S13 index recommendations presented on user redirection; not agreed. See schema
topic for six explicit indexes and reuse of existing PK/UNIQUE indexes. Worker
freshness index deferred initially; publisher joined priority still requires ordering,
and PENDING reconciliation indexes await protocol. S12 comparison scope parked.

S13 resolved: user approved all six explicit starting indexes and reuse of PK/UNIQUE
indexes, with no extra attempts/workers indexes initially. See [agreement](design-questions/08-database-schema.md#s13-agreement-starting-indexes).
Deferred query-specific indexes and joined-priority query mechanics remain open.
Next planned discussion resumes S12 comparison scope; no new proposal this turn.

## Latest API agreement (supersedes historical open API/S12 entries)

The complete [API contract](design-questions/09-api-contract.md) is accepted.
Comparison includes original type/payload/defaulted priority/requested schedule;
normalization and validation-before-lookup are agreed. Retain key bindings for job
lifetime with no cleanup/reuse initially. Payload/results, empty-batch rejection,
progress rounding/nullability, cancellation race behavior and all HTTP responses
are agreed. Earlier chronological entries calling these open are historical.
Original-input persistence and atomic concurrency protocol remain unresolved;
no physical comparison column or implementation is selected.

## Validation scope resolved

Email/webhook use native Pydantic EmailStr/HttpUrl validation and messages mapped to
the agreed 422 envelope. HttpUrl standard maximum is 2083 characters. Batch count is
1–10 and items have no content/type schema beyond being JSON values; this supersedes
object-only items and the open batch-count ceiling. General body/other string limits,
original-input persistence/concurrency and prior infrastructure follow-ups remain open.
See [API contract refinement](design-questions/09-api-contract.md#validation-refinement-pydantic-and-mock-batch-scope).

## S12 storage resolved; concurrency proposal awaiting input

See [schema proposal](design-questions/08-database-schema.md#s12-proposal-preserve-only-the-missing-immutable-input).
Accepted: immutable nullable requested_scheduled_at TIMESTAMPTZ, reuse immutable
type/payload/priority. NULL for omitted/null, explicit past input retained too;
never rewrite on retry. No snapshot/hash/extra table/index. Proposed separately:
unique-key INSERT DO NOTHING then separate READ COMMITTED SELECT/compare. This
concurrency protocol is not yet accepted. API behavior stays agreed.

# Current System Design

Status: full-system design with incremental delivery. Specs 00–06 have application
implementation and recorded verification; the authorized dashboard extension is
implemented with verification recorded in the client topic. This document consolidates
agreed behavior, including future behavior; implemented scope is distinguished below.

## How to maintain this document

Client extension implementation was directly authorized on 2026-12-04: Vue 3,
TypeScript, Vite and Tailwind dashboard; same-origin proxy; health SSE; ordinary
job operations; and a bounded server-generated mixed-job burst. See the
[implementation record](design-questions/10-client-app.md#implementation-authorization--2026-12-04).
The core four lifecycle tables remain; migration 002 adds a fifth, workloads,
for atomic whole-burst receipts. A receipt's normalized input and generated IDs,
all ordinary jobs and their outbox intents commit together. Same UUID/input
replays IDs, different input conflicts, and a failure cannot partially accept a
burst. Counts total 1–100. Reuse the existing submission operation and DB timeout;
no direct-to-broker path, background generator or new job execution policy.

Health SSE uses one subscriber-driven loop per API process and a one-slot queue
per connection. It emits existing health JSON (including unavailable) as named
health events, waits 2s after collection, and advertises a 3s reconnect interval.
The dashboard marks connection loss or 12s without a snapshot stale. Jobs use
separate nonoverlapping configurable polling. These are snapshots, not an ordered
event history or an atomic global state. Existing health probe limits remain.

After each agreed design answer, update the affected responsibilities, data,
transitions, atomic operations, and invariants together. Check for conflicting
rules before marking a question resolved. Link to reasoning rather than copying
full discussions here. Keep unknowns explicit; do not silently turn recommendations
into decisions. Split this document only when its size makes navigation difficult.

- [Assignment plan](assignment-plan.md): requirements, scope, and delivery planning.
- [Design questions](assignment-plan.md#design-discussion-record): reasoning and agreements.
- [Decision summary](../DECISIONS.md): concise submission-facing rationale.
- [Open question register](open-design-questions.md): unresolved cross-topic contracts.

## Spec 01 implementation and accepted protocols

The release-scope statements in this section describe spec 01 historically;
spec 02 below supersedes its temporary scheduling/type/retry limitations.

User authorized implementation and accepted D1–D9 and the HTTP/persistence/transport
verification seams on 2026-12-03. The [protocol record](specs/01-submit-and-complete.md#implementation-authorization-and-concrete-protocols-2026-12-03)
settles earlier open SQL, transport, timeout and basic drain details for this slice.
The code now installs the accepted four tables/six indexes through Yoyo, and runs
API, worker and a single outbox publisher as separate roles. Only immediate mock
email submission/retrieval/completion and dependency-free liveness are exposed.
Future schedules and other valid types return explicit temporary 422 errors;
validation precedes key lookup, and existing email-key replay/conflict precedes
new schedule eligibility. Later operations have no placeholder success routes.

READ COMMITTED is explicitly set per operation. Unique-key INSERT arbitration and
a separate fresh SELECT compare original fields with JSONB equality; requested
schedule is immutable UTC input. Job/outbox commit together. All claim, renewal,
completion and reconciliation operations lock the job row before sampling
clock_timestamp(); job-before-attempt lock order is consistent. Reconciliation on
a fresh connection waits for the original in-flight transaction before inspecting
the token/state/lease. An acknowledged commit is required for new submission success.
Every successful claim installs a token/lease and records one attempt; only an
unexpired owner may renew or finalize job and attempt atomically.

The publisher selects 20 fully ordered intents, performs broker I/O outside SQL
locks and marks only after mandatory positive confirmation. A crash/uncertain mark
can duplicate sends. Idle-only basic.get reserves one delivery without a waiting
buffer. Non-robust connections and bounded close recover unresolved deliveries;
ack write failure is ambiguous with this client, so delivery tags are not blindly
retried. Confirmed ownership survives broker acknowledgement failure while its
lease stays valid. Missing/noneligible authoritative states are acknowledged
without handler execution. No consumer performs expired-lease recovery.

Defaults: operation DB/broker 5s, SQL statement/lock 3s, reconnect/idle poll 1s,
lease 30s, heartbeat 10s, local margin 1s, outage wait 10s and worker drain 15s.
A conservative monotonic deadline begins before each granting operation, also
capped by remaining DB TTL; it wins over longer outage/operation/drain settings.
An independent lease watchdog stops local work even while bounded driver
cancellation cleanup completes (up to ten additional seconds). Observed ownership
failure also stops local work. Temporary DB renewal failure pauses
progress and resumes only after a conditional valid-owner renewal. Uncertain
completion retains the action result and reconciles without rerunning the handler.

UUID4 IDs, restrictive FKs including attempt worker identity, ownership pairs,
terminal/result and attempt-outcome pairing checks are installed; no cleanup or
cascade deletion exists. Worker rows provide historical identity, not live presence.
No general body ceiling is selected; invalid Unicode/NUL/nonfinite numbers are
rejected before persistence to respect JSON/PostgreSQL representability.
Scheduler/retry/recovery, presence and diagnostic health remain future milestones;
an abandoned processing job may stay stranded until spec 04. The broader lifecycle
sections below describe the final agreed design, not additional implemented routes.

## Spec 02 implementation and accepted protocols

User requested implementation and explicitly accepted D1–D6 and additional real
HTTP/Store/wire-fault verification controls on 2026-12-03. See [spec 02](specs/02-schedule-fail-and-retry.md).
Email and webhook now support immediate and future submission. DB wall time inside
submission determines scheduled versus pending; only pending gets an initial intent.
Immutable requested_scheduled_at remains unchanged through promotion and retries.
Report/batch submissions stay explicitly unsupported until spec 05.

The scheduler polls every configurable 1s, selects at most 20 due rows ordered by
available_at/id with FOR UPDATE SKIP LOCKED, then rechecks status and clock_timestamp()
after locking. The indexed candidate scan uses statement_timestamp() as a conservative
cutoff; the post-lock sample authorizes the transition. Pending transition and one
fresh outbox intent commit atomically. No broker I/O occurs inside these transactions.
Scheduler and publisher run as independent supervised tasks in one maintenance role;
expected dependency failures retry with bounded pauses, unexpected task exit fails
the role, and shutdown is bounded. Broker outages cannot block DB-only promotion.

Mock webhook sleeps 1–2s and independently chooses success with probability 0.8,
or a typed simulated failure with probability 0.2; no HTTP is sent. Only that typed
failure becomes Job.error. Infrastructure/programming faults and cancellation do
not become business failures. The existing heartbeat/watchdog/drain covers both actions
and both finalization paths. A test-only worker entry point injects outcomes by
ID/cycle/committed attempt; production entry points expose no outcome controls.

Failure locks the job before sampling wall time, checks unexpired token ownership,
and finalizes its unresolved cycle/attempt-matched history and job together. It
clears ownership, retains started_at and attempts, keeps result null, and either
schedules exponential backoff or records terminal FAILED. Defaults are 30s/60s,
three total claims. Backoff uses current configurable positive finite base with fixed
multiplier 2, without jitter; budget remains snapshotted per job. Startup validates
representable new-job deadlines; legacy overflow rolls back without partial writes.
The error survives scheduling/promotion and clears only on the next committed claim.

Failure commit ambiguity is reconciled on a fresh connection under the same job
lock before reading token history. Recorded failure proves success even after later
promotion/claim/manual retry; only unresolved matching history plus still-valid
ownership permits another write. If reconciliation fails, keep reconciling without
rerunning the action or issuing another mutation. Ownership loss/expiry stops work.

POST /jobs/{id}/retry requires strict positive expected_retry_cycle. Locking serializes
FAILED plus expected-cycle checks, increment/reset and immediate pending intent.
It preserves identity, immutable input, stored budget and history; resets summaries,
cycle timestamps, ownership and any batch checkpoint. Ambiguous commit returns 503:
GET current job, and retain the original expected cycle if resending. Do not replay
old success or infer another cycle is authorized. Full recovery remains spec 04;
a crashed or unresolved PROCESSING job can still be stranded.

## Spec 03 implementation and accepted protocols

The user explicitly confirmed D1–D5 and HTTP/Store/wire-fault/Broker/process
verification controls on 2026-12-03. GET /jobs and POST /jobs/{id}/cancel are now
implemented; later recovery/types/diagnostic-health scope remains planned.

Listing validates a single status/type plus decimal limit 1–100 and offset >=0,
rejecting unknown/repeated keys. Store owns one parameterized AND-filtered query
ordered by created_at DESC/id DESC, fetching limit+1, returning full Jobs without
a total. Existing indexes are retained after representative EXPLAIN inspection;
offset pages shift with concurrent changes and have no stable snapshot or byte cap.

Cancellation shares claim/scheduler job-row locking and samples clock_timestamp()
after locking. Only pending/scheduled change to cancelled with finished_at; repeat
cancel is unchanged success. Processing (even expired), completed and failed conflict.
It preserves error, started_at, eligibility, checkpoint, budget/cycle, identity,
original input/key and all historical attempts/intents. Ownership stays cleared.
Nonempty command bodies are invalid. Return success only after acknowledged COMMIT;
unconfirmed/unavailable requests return cancellation-specific GET/safe-resend advice.

Cancel never contacts RabbitMQ or deletes outbox intents. Existing worker state
classification retires stale/late cancelled prompts without an action/new attempt.
No recovery or exactly-once external-effect guarantee is introduced. Separate outbox,
fresh Broker and causally gated single-worker checks establish priority scope without
weakening the native returned-message exception. Test gates exist only in a test
entry point; production policies and dependencies are unchanged.

## Responsibilities and deployment

| Responsibility | Agreed behavior | Still open |
| --- | --- | --- |
| API | FastAPI with Pydantic for API data models and input validation. Accept submissions and expose job operations required by the brief; immediate submission persists job and outbox intent atomically | General body/string limits remain an accepted interim gap; remaining routes await later specs |
| Database | PostgreSQL. Authority for lifecycle, eligibility, attempts, ownership, and results; stores durable publication intent | Later transition protocols and any future cleanup/retention policy |
| Queue | RabbitMQ selected; carries job-ID prompts without execution authority; native returned-message priority exception accepted | HA/multiple maintenance instances are out of scope |
| Outbox publisher | Retries outstanding publication intent; marks published after queue acceptance; may publish duplicates | Concurrent publishers need future coordination; one publisher implemented |
| Worker | Claims atomically, executes only after claim commit, renews lease, and uses conditional ownership-checked updates | Later handler/checkpoint behavior and expanded spec 04 fault verification |
| Recovery | Sole authority for lease-expiry transitions; periodically detects expired PROCESSING claims and conditionally schedules retry or records terminal failure | Concurrent scan/transition implementation; placed in maintenance, scan every 5s |
| Scheduler | Makes due SCHEDULED jobs PENDING and creates outbox intent atomically | Implemented by spec 02; configurable 1s, batches of 20 with SKIP LOCKED |

Agreed application process roles: API, execution worker, and one maintenance
process, sharing a codebase and Docker image with distinct startup commands.
Maintenance supervises independent async loops for outbox publication, due-job
scheduling, and expired-claim recovery. Workers still pull prompts and claim directly;
maintenance is not a central assignment manager. API/worker scaling does not
multiply maintenance loops.

Initially deploy one maintenance instance, accepting a temporary pause in maintenance
if it fails. Restart resumes from durable state. Multiple maintenance replicas
require explicit coordination before deployment; one instance does not eliminate
atomic transition/duplicate-safety requirements. Independent loops prevent broker
failure from blocking DB-only scheduling/recovery. Expected dependency failures use
bounded retries; unexpected loop termination must be observed and cause visible
failure/process restart rather than silent partial maintenance. Exact supervision,
retry settings, startup commands and basic shutdown are implemented for spec 01 above;
scheduler supervision is implemented in spec 02; recovery remains later work.

The agreed /health does not prove maintenance progress. Maintenance presence or
progress reporting is explicitly deferred as a more-time improvement; no implicit
health change.
Python 3.11+, relational persistence, queue/cache technology, and Docker Compose
are assignment constraints. Locked uv tooling is selected in spec 00.

## Selected database and API stack

PostgreSQL is the relational database. FastAPI with Pydantic is selected for the API,
data modeling and input validation. These selections preserve the existing DB
authority, transactional outbox, atomic claims and lease contracts. Pydantic modeling
does not select a database schema. Use a PostgreSQL driver directly with SQL, without
an ORM, behind a persistence module interface shared by callers and behavioral tests.
Hide driver/SQL details and preserve signatures plus transaction, ownership, result
and error contracts when changing implementation. Atomic multi-write operations
belong inside that module. Spec 01 confirms the production Store interface and
HTTP/persistence/transport seams. Spec 00 pins the compatible runtime, Psycopg and
Yoyo tooling; no automatic upgrade policy. General body/string ceilings remain an
accepted interim gap; diagnostic health probes belong to spec 06.
See [decision and follow-ups](design-questions/07-database-and-api-stack.md).

## Queue technology selection requirements

This checklist consolidates existing agreements. RabbitMQ is now selected with an
explicit returned-priority exception; one local node, durable shared quorum queue
and retained volume are agreed as starting topology. Spec 00 selects client and
configuration; spec 01 implements the protocol. Historical selection criteria
below explain the complete
transport solution (broker/storage, Python client, configuration, and any required
selection logic), rather than requiring every behavior to be a native feature.
The earlier comparison permitted multiple queues and non-native selection mechanisms
and set streaming alternatives aside. Those evaluation criteria do not change the
now-agreed single shared quorum-queue topology.

### Required behavior and compatibility

| ID | Requirement | Meaning for selection |
| --- | --- | --- |
| QT1 | Deliver job-ID execution prompts | Preserve the referenced job identity. Make submitted priority available to selection, through message metadata, queue placement, or another explicit mechanism. Full payloads/results need not live in the transport. |
| QT2 | Prefer higher-priority available prompts | Higher application values mean more urgent. Apply strict submitted priority to ordinary fresh available prompts; RabbitMQ returned/redelivered ordering is an explicitly accepted exception and can select lower priority first. No frequency/delay bound. Normal outbox publication delay is accepted. No global ordering over unpublished DB jobs, preemption, or completion-order guarantee. Outbox separately selects outstanding candidates by descending priority. |
| QT3 | Fit independent workers and controlled receiving | Workers receive work and claim directly in DB, without a central assignment manager. Support parallel worker processes with one active handler per process. P3 agreed: one receive/resolution only when idle and ready to claim/execute; no local waiting buffer or new receives while executing, DB-paused or draining. An unresolved delivery occupies the slot until resolved or reservation lost. Spec 01 uses idle-only basic.get without prefetch. |
| QT4 | Allow explicit retirement of the received delivery | After confirmed DB claim, attempt acknowledgement before handler execution. Also retire individual deliveries classified as unneeded under the existing DB-state rules. Never require purging every prompt for a job ID. An equivalent transport operation is acceptable; native AMQP acknowledgements are not mandated. |
| QT5 | Keep unresolved deliveries recoverable | During DB outage or unresolved claim/classification, pause new receives and do not acknowledge unresolved deliveries or execute without confirmed ownership. Agreed D5: use transport-managed restoration after a configurable period so unresolved deliveries become available for normal DB claim/classification; earlier restoration on detected disconnect is allowed. Prefer built-in recovery. Spec 01 uses bounded reconciliation followed by connection close for restoration; no exact recovery deadline or permission to reclaim PROCESSING is implied. Later RabbitMQ priority exception is recorded under QT2. |
| QT6 | Provide an observable publication outcome | The publisher must distinguish confirmed acceptance from failure/uncertainty before marking outbox intent published. Retrying an uncertain publication must be safe through duplicate-tolerant DB claims. Spec 01 checks mandatory publication returns and Basic.Ack confirms. |
| QT7 | Permit repeated prompts throughout a job's lifecycle | Duplicate publications are expected. Automatic/manual retry must be able to publish fresh prompts for the same logical job. Transport deduplication/retained IDs must not suppress those legitimate publications. |
| QT8 | Preserve database authority | Delivery or transport locks never authorize execution. DB conditional claims, tokens, leases, attempt budget, cancellation and results remain authoritative. Transport retry/stall features must not independently change business state or charge attempts. |
| QT9 | Fit Python 3.11+ and async worker supervision | A usable client/integration must allow receiving, publication, acknowledgement and bounded error handling without blocking the agreed async handler/heartbeat supervision. Spec 01 uses aio-pika/Psycopg async operations. |
| QT10 | Fit the agreed local deployment | Runnable with the application roles through Docker Compose. API, workers and maintenance remain independent processes; no requirement for a managed cloud service or a highly available broker cluster has been agreed. |

QT2 reflects the explicitly revised agreement: RabbitMQ selected with native
returned-message ordering exception. This supersedes original P4's unconditional
strict returned-priority rule. No custom normalization/selector is required to
restore it. Ordinary-priority and all DB ownership safety rules stand. User's
sub-percent/up-to-1% return-rate expectation is unmeasured, not a verified limit or
protocol assumption. Disclose this exception against the literal unconditional
priority wording of the brief; do not claim strict ordering on recovery paths.
Multiple queues alone still do not prove atomic highest selection.

P3 agreed: priority is evaluated at atomic transport selection/reservation, not DB
claim commit. A later higher-priority arrival does not displace already selected
work. Concurrent DB claims/handler starts/completions can reorder; no global order
for these events is promised. For ordinary fresh work, lower priority must not be chosen while
higher priority is selectable; accepted native returned-message exception applies. Multiple-queue solutions must justify that point.

QT4 does not mean acknowledgement must succeed before execution: the agreed
bounded retry/log-and-proceed policy applies under confirmed valid DB ownership.
QT5 concerns unresolved deliveries; after confirmed claim and successful retirement,
DB lease recovery supplies the subsequent crash-recovery path.

### Historical evaluation criteria (selection resolved by specs 00/01)

- **Durability and retention:** selected topology uses a durable RabbitMQ quorum
  queue with retained local storage. Preserve accepted queued prompts across ordinary
  broker/container restart with retained storage. No broker HA or zero-loss guarantee
  for abrupt host/power failure, disk loss or volume deletion. The earlier hypothetical
  ephemeral fallback is not part of the selected topology.
  D2 agreed: require confirmation of acceptance into the intended transport
  queue/storage under selected configuration, including routing validation where
  needed; a local send alone is insufficient. No universal per-message fsync or
  replication requirement. Failure/uncertainty leaves intent outstanding for retry;
  later loss is an accepted limitation (see backlog below). Acceptance is not execution or indefinite
  retention. D3 agreed: no intentional time-based waiting-prompt expiry or idle-queue
  expiry/deletion initially, with an explicitly agreed exception: an empty,
  unreferenced queue definition may be automatically removed and recreated, provided
  no waiting prompts expire or are lost through that cleanup. Retire individual
  prompts through agreed disposition rules. This is not unlimited storage or retention after acknowledgement. Mandatory
  product retention limits require explicit exception review. Exact product/client
  mechanics remain open. D4 agreed: no intentional overflow eviction/drop; prefer
  publication rejection/backpressure on resource pressure with bounded publisher
  waits. Failed/uncertain acceptance leaves outbox intent outstanding for retry.
  No invented numerical capacity limit or new API admission policy; confirmed DB
  submission can succeed while transport is blocked. Backlog can grow; finite
  resources and sustained exhaustion do not guarantee progress or zero loss.
  Exact product configuration remains open.
  See [D1 agreement](design-questions/06-queue-technology.md#d1-agreement-preferred-restart-persistence-with-ephemeral-fallback).
- **Health and statistics:** bounded, read-only dependency checks are required.
  Expose ready-message depth where supported, with precise meaning. The agreed
  health contract permits null plus explanation for unsupported/unknown metrics
  and reports degraded when statistics are missing. A native exact ready-depth
  metric is therefore useful, not an unconditional product-selection blocker.
- **Priority details:** agreed application integer range 1–3, default 1 (lowest).
  Preserve distinct urgency levels in transport mapping, still open. P2 agreed:
  use built-in equal-priority FIFO where provided, without custom restoration or
  guaranteed tie order across retries/duplicates/redelivery/concurrent claims.
  No original-age advantage guaranteed for retry; old prompts retain job-ID semantics.
  P5 agreed: outbox priority DESC, intent creation time ASC, stable unique intent ID,
  ordered before bounded batch selection. New retry intents have new
  intent age; no original-job-age advantage. Exact receive/client configuration
  remains open; revised P4 accepts RabbitMQ returned-message ordering exceptions. Capacity gating/selection scope is agreed under P3. Preserve base priority for automatic/manual retries without boost;
  aging and weighted fairness remain deferred.
- **Operational fit / PF1 agreed:** no numerical throughput, latency, backlog-size,
  availability or maximum publication/pickup/recovery-delay target is necessary:
  the brief supplies none. Retain all six assignment test areas as baseline;
  integrate focused queue-protocol checks where useful, adding only necessary
  distinct scenarios after selection. No fixed extra count or standalone load-test
  project. Real-dependency scenarios demonstrate practical behavior, not production
  capacity. Harness deadlines catch hangs, not service guarantees. Exact test seams
  remain open, and no checks have run.

### Responsibilities that need not be native queue features

DB/application logic already owns scheduling and 30s/60s retry backoff, three-attempt
cycles and attempt history, atomic job claims and lease recovery, cancellation,
submission idempotency for at least 24 hours, payload/results and batch checkpoints.
Queue selection must integrate with those contracts; it need not reimplement them.
Exactly-once external effects, interruption of running work, guaranteed fairness,
a DLQ, and retained-event replay are not baseline transport requirements. DLQ is
deferred; replay is outside the current queue evaluation.

Technology capabilities and alternatives belong in the
[queue discussion](design-questions/06-queue-technology.md). Use QT1–QT10 and the
qualified evaluation items above for configuration and protocol validation. Earlier
alternative recommendations are historical; RabbitMQ and its starting topology are agreed.

## Selected RabbitMQ starting topology

Agreed starting point: one RabbitMQ node/service in local Compose, one durable
quorum work queue shared by all priorities and independent workers, and retained
broker data volume. No broker HA or extra priority queues. Native returned-message
priority exception is accepted as recorded under QT2. Configuration may be tuned
later; this does not authorize implicit changes to agreed behavior or extra
infrastructure. Broker/client versions and essential configuration remain open
(researched candidates 4.4.1 / aio-pika 10.2.3 are not accepted pins).
See [topology agreement](design-questions/06-queue-technology.md#t1-agreement-minimal-rabbitmq-starting-topology).

User delegates essential RabbitMQ delivery/configuration details to the future
implementation/spec agent session. That session must preserve the agreed transport
contracts and explicitly surface incompatibilities; this delegation does not mark
the details resolved or authorize implementation in the current design session.

## Worker topology and observability

Agreed: independent workers pull prompts from the queue; no central assignment
manager initially. Each process supervises receiving, one active handler, and
heartbeats locally. Additional worker processes provide parallel execution.
Use all-async supervision, heartbeat tasks, and handlers for the mock I/O workloads.
Operations must yield so execution does not block heartbeats; observe task failures
and scope DB sessions separately for concurrent operations. Blocking integrations
may later warrant targeted thread offload; CPU-heavy work may warrant processes.
Runtime libraries are locked in spec 00; spec 01 uses asyncio supervision.

Agreed configurable defaults: 30-second job lease, job renewal every 10 seconds,
worker-presence report every 10 seconds, presence stale at age >= 30 seconds, and
expired-job recovery scan every 5 seconds. Each successful renewal sets expiry to
DB time plus 30 seconds, rather than adding to the old deadline. Presence staleness
is observational; recovery checks job leases. These are initial tuning values, not
measured guarantees. Expiry detection precedes retry backoff and delivery delays;
a renewable lease is not a handler runtime limit. Spec 01 settles DB timeouts and
conservative local tracking above; presence/recovery are not implemented yet.

Job heartbeats renew the authoritative job lease conditionally. Separate process
heartbeats maintain a lightweight workers registry in the relational database,
including while idle. Conceptual data: unique process-start worker ID, start time,
last-seen time, reported idle/busy/draining mode, and optional current job ID. Link
worker identity to attempt history for diagnostics; it does not replace claim tokens.
Reported presence/activity may be stale and cannot authorize execution or recovery.

Health/statistics sources: jobs for lifecycle counts, attempts for outcomes/retries,
workers registry for recently seen processes and reported activity, and broker for
queue depth/availability. Queue depth differs from logical pending-job count.
Distinguish API/dependency availability from worker availability.

Agreed endpoints: GET /health/live checks API liveness without dependency queries;
GET /health returns a timestamped diagnostic summary with reasons, bounded DB/broker
checks (up/down/unknown), fresh worker counts by idle/busy/draining mode, DB counts
across all six current job statuses, broker ready-message depth if supported, and
outstanding outbox-intent count. Worker freshness uses the agreed 30s threshold;
stale records do not count as current capacity. Draining workers accept no new work.
Ready depth counts selectable prompt copies across all configured priority queues,
excluding reserved/unacknowledged deliveries. Duplicate/stale copies count; it is
not unique jobs or DB PENDING count. Outstanding outbox count counts intent records,
not unique jobs. If any queue component cannot be measured, total ready depth is
null with reason, not a partial sum presented as total. No additional in-flight,
throughput/latency or historical transport metrics required initially. Reuse the
bounded read-only stats query for dependency checking where sufficient; exact
product probes remain open.
Unknown/unsupported metrics are null with explanation, never fabricated zeroes.

GET /health returns 503/unavailable if required DB/broker checks fail or cannot be
confirmed; otherwise 200/degraded if no fresh idle/busy workers or statistics are
missing; otherwise 200/healthy. This diagnoses overall availability: a broker
outage can still permit durable submission through the outbox. Busy workers alone
are not degradation. Failed mock jobs do not automatically fail infrastructure
health. Checks are read-only and bounded; observations across sources are not a
global atomic snapshot. Current job counts are not lifetime attempt outcomes.
Caching, backlog alarm thresholds and attempt-rate/latency analytics are deferred.
Health field names are agreed in the API contract. Timeout values, registry cleanup,
and concrete broker probes/metric support remain open.
See [worker discussion](design-questions/02-worker-crash-recovery.md#discussion-worker-coordination-presence-and-statistics).

## Persisted data concepts

The four-table layouts, types and nullability for jobs, job_attempts, outbox and
workers are agreed, along with the original-schedule column and starting indexes.
The summaries below retain explicit gaps in constraints, retention and protocols;
layout acceptance does not resolve those gaps or authorize implementation.

### Job

| Data | Purpose and decision status |
| --- | --- |
| Identifier | jobs.id is a PostgreSQL UUID primary key, generated by the application before the submission transaction; referenced by attempts/outbox and queue messages. UUID4 selected in spec 01; identity does not establish business ordering or replace submission idempotency |
| Type | jobs.type is non-null text with CHECK allowing email, webhook, report and batch; matching Pydantic validation; new types require migration and handler/validation changes |
| Original requested schedule | jobs.requested_scheduled_at nullable TIMESTAMPTZ; immutable validated UTC input, NULL if omitted/null, including explicit past input for immediate jobs; separate from mutable available_at |
| JSON payload | jobs.payload is non-null JSONB with job-type-specific Pydantic validation; satisfies assignment page 4 JSON payload requirement. Type-specific input shapes agreed in the API contract; additional DB shape checks remain open |
| Status | jobs.status is non-null text with CHECK allowing scheduled, pending, processing, completed, failed and cancelled; matching application named values; no default, submission explicitly chooses pending/scheduled. Conditional transactions enforce transitions/ownership beyond value membership |
| Priority | jobs.priority INTEGER NOT NULL DEFAULT 1 with CHECK 1–3; higher values are more urgent; non-preemptive next pickup, no interruption of claimed/running jobs. Publish outstanding candidates in descending priority without speeding up polling; priority-aware dequeue among available prompts is required. Normal publication delay is accepted, so no global ordering over unpublished DB work; identity priority mapping and idle pull are implemented in specs 00/01; equal-priority queue and outbox policies are agreed above |
| Attempts and max attempts | Store current-cycle attempts and max_attempts on each job, retaining the latter to meet the assignment job model. Snapshot the globally configured default (initially 3) into max_attempts at submission; config changes affect new jobs, existing jobs retain their budget. Claim/failure/recovery decisions use the persisted value. attempts INTEGER NOT NULL DEFAULT 0; max_attempts INTEGER NOT NULL with no DB default, explicitly supplied at submission; CHECK max_attempts > 0 and attempts BETWEEN 0 AND max_attempts. Manual retry preserves max_attempts and resets attempts to zero. Increment attempts on committed claim; default budget is three attempts per retry cycle; manual retry resets current-cycle attempts to zero |
| retry_cycle | jobs.retry_cycle INTEGER NOT NULL DEFAULT 1 with CHECK >= 1. Starts at 1; each accepted manual retry increments it, preserving the same job identity and payload |
| ownership_token | Nullable UUID, no default; present exactly while processing and cleared on exit. Fresh UUID per claim, also held in worker memory; authorizes only that claim's conditional writes |
| lease_expires_at | Nullable TIMESTAMPTZ, no default; present exactly while processing and cleared on exit; extended by valid conditional heartbeats. Expiry alone does not clear either ownership field; recovery transitions expired processing jobs |
| available_at | Non-null TIMESTAMPTZ; earliest execution eligibility for scheduled work and delayed retries |
| Result | jobs.result is nullable JSONB; SQL NULL until successful output exists; saved atomically with COMPLETED and attempt finalization under ownership/lease checks; cleared on manual retry. Batch checkpoints stay separate. Type-specific result objects and public nullability agreed in API contract; state/result checks are installed in spec 01; history snapshots remain deferred |
| Error/outcome information | jobs.error is nullable JSONB, null or safe code/message as agreed in the API contract. Record expired-attempt outcomes; per-attempt history in job_attempts; clear error/result on manual retry. Historical error detail/retention remain open |
| created_at, started_at, finished_at | TIMESTAMPTZ columns; created_at non-null, started_at/finished_at nullable. created_at is preserved; started_at is the first committed claim in the current cycle and survives automatic retries; finished_at records COMPLETED, exhausted FAILED, or CANCELLED for the current cycle; manual retry clears started_at/finished_at |
| completed_item_count | Nullable INTEGER, initially 0 for batch, NULL for other types; batch-only durable completed-prefix checkpoint; conditional update after each successful item; preserved across automatic retries, reset on manual retry |
| Progress | Batch only, derived from completed_item_count / total items; percent rounded to two decimals; non-batch progress null; empty batches rejected with 422 |
| Submission idempotency key | Nullable unique TEXT idempotency_key, optional supplied key; required duplicate prevention and retention of at least 24 hours. Same key and matching submission returns existing job; same key with differing payload returns HTTP 409. No new job/intent or mutation in either case. Retain keys at least 24 hours. Full original-input comparison, normalization, validation-before-lookup, lifetime bindings and immutable original-input storage agreed; unique-key INSERT/fresh SELECT arbitration is implemented in spec 01 |

An ownership token identifies an attempt, not the job or worker process. A stable
external-action idempotency key is a different concept; no provider integration
has been selected.

### Job attempt (job_attempts)

One row per committed claim, linked to its job. It preserves previous outcomes even
when current job state changes or manual retry is requested. Create it atomically
with claiming and incrementing attempts; finalize it atomically with completion,
failure, or expired-claim recovery. Rejected claims leave no committed attempt row.

Agreed columns: ownership_token UUID primary key; job_id UUID NOT NULL FK jobs.id;
retry_cycle INTEGER NOT NULL CHECK >= 1; attempt_number INTEGER NOT NULL CHECK >= 1;
worker_id UUID NOT NULL; claimed_at TIMESTAMPTZ NOT NULL; outcome nullable TEXT
with CHECK allowing completed, failed, lease_expired; outcome_recorded_at nullable
TIMESTAMPTZ; error nullable JSONB. SQL NULL outcome means unresolved, not a fourth
string value. UNIQUE(job_id, retry_cycle, attempt_number) is agreed. An attempt's
failed outcome does not imply terminal job failure. Spec 01 installs the restrictive
worker FK and outcome/timestamp pairing constraint, with no cleanup. History
snapshots and historical API exposure remain later work.

Historical tokens do not grant ownership: all worker finalization still checks the
current job claim and unexpired lease. Stale workers cannot overwrite recovery's
finalized attempt. LEASE_EXPIRED describes an ownership outcome, not proof of a
physical crash or absence of external effects. Claim time is not handler-start time;
recovery recording time is not a known execution-end time. Future performance
presentation must preserve these distinctions. This history is separate from logs.

### Outbox record

Agreed columns: id UUID primary key; job_id UUID NOT NULL FK jobs.id;
created_at TIMESTAMPTZ NOT NULL; published_at nullable TIMESTAMPTZ. NULL published_at
means outstanding; set only after confirmed intended queue acceptance. Multiple
publication intents can arise over a job's lifecycle, so job_id is not unique.
Read priority from jobs rather than duplicate it. No publisher lease/retry metadata
columns selected initially. Spec 01 uses one publisher; multiple publishers require
future coordination. Starting indexes are installed; no retention/deletion policy.

Immediate submission creates the job and intent together. Future scheduling stores
waiting work in the job row; its outbox intent is created when the scheduler makes
that job PENDING. Queue acceptance is not proof of job execution.

### Submission idempotency behavior

Distinguish duplicate submissions from client key-reuse bugs: same supplied key
and matching submission return the existing job; same key with differing payload
returns HTTP 409 Conflict with an explanatory error. Neither case creates duplicate
job/outbox intent or mutates existing work. Retain keys at least 24 hours.
User explicitly reaffirmed this distinction after re-reading the brief: its existing-
job rule covers duplicates; mismatched work must surface a client bug. The brief
does not spell out this mismatch case; disclose the chosen interpretation.

Compare original validated type, payload, defaulted priority and requested schedule.
Normalize timestamps to UTC microseconds (reject finer precision), omitted/null
schedule equivalent; preserve explicit past inputs. Ignore object key order, preserve
array order and exact validated strings, including standard Pydantic normalization;
JSON numbers compare by value, booleans distinct.
Validate before lookup. Matching key returns 200 current Job, mismatch returns 409.
Optional case-sensitive header key is 1–255 ASCII letters/digits/hyphen/underscore/
period. Retain bindings for job lifetime; no cleanup/reuse initially (>=24h). Preserve
original inputs using immutable type/payload/priority and the accepted nullable
requested_scheduled_at TIMESTAMPTZ column. Omitted/null => SQL NULL; explicit past
inputs remain stored even for immediate jobs. Never rewrite on lifecycle changes.
Unique-key INSERT plus separate fresh SELECT is implemented in spec 01; mutable
available_at cannot reconstruct original schedule. See the accepted API contract.
Manual-retry 409 preconditions are separate and unchanged.
See [latest S12 correction](design-questions/08-database-schema.md#s12-correction-retain-duplicate-versus-conflict-distinction).

### Worker presence (workers)

Agreed columns: id UUID primary key (new per process start); started_at and
last_seen_at TIMESTAMPTZ NOT NULL; mode TEXT NOT NULL with CHECK idle/busy/draining;
current_job_id nullable UUID FK jobs.id. No mode default or online flag selected.
Freshness is derived from last_seen_at; draining can still report a current job.
Presence remains observational. Spec 01 installs a restrictive attempt worker FK
and retains identities/history without cleanup; live presence updates await spec 06.

The four-table layouts are agreed; see [schema agreement](design-questions/08-database-schema.md#s11-agreement-four-table-layout-and-attempt-constraints).
Spec 01 authorizes and installs these layouts, six indexes and concrete constraints;
later transition/checkpoint protocols and optional cleanup remain future work.

## Agreed starting indexes

Reuse indexes from primary keys and unique constraints, including jobs.idempotency_key
and job_attempts(job_id, retry_cycle, attempt_number). Add six B-tree indexes:

| Table | Keys | Predicate |
| --- | --- | --- |
| jobs | status | none |
| jobs | type | none |
| jobs | available_at, id | status = 'scheduled' |
| jobs | lease_expires_at, id | status = 'processing' |
| outbox | created_at, id | published_at IS NULL |
| outbox | job_id | published_at IS NULL |

No extra job_attempts or workers indexes initially. Outstanding outbox job_id index
is non-unique. Publisher still joins jobs and sorts by agreed priority/intent-age/ID
before LIMIT; these indexes do not establish joined priority order. Listing-order and
worker freshness indexes remain deferred pending query needs. Lease renewal pays index-update cost. No runtime plans verified.
See [S13 agreement](design-questions/08-database-schema.md#s13-agreement-starting-indexes).

## Lifecycle and transitions

| From | To | Responsible party and condition |
| --- | --- | --- |
| New immediate submission | PENDING | API saves job/outbox together; spec 01 implements unique-key INSERT arbitration |
| New future submission | SCHEDULED | API persists future available_at; schedule is aware timestamp, future at submission DB time |
| SCHEDULED | PENDING | Scheduler checks due time and atomically creates outbox intent with status change |
| PENDING | PROCESSING | Worker atomically checks PENDING and remaining budget; no available_at recheck, increments attempts, sets fresh token and lease |
| PROCESSING | PROCESSING | Current owner with unexpired lease can heartbeat or update progress conditionally |
| PROCESSING | COMPLETED | Current owner with unexpired lease records result and clears current error conditionally |
| PROCESSING | SCHEDULED | Valid owner reports failure, or recovery conditionally handles expired claim; budget remains; invalidate ownership and persist backoff eligibility/outcome |
| PROCESSING | FAILED | Failure or expired-claim recovery exhausts budget; record outcome and invalidate ownership; no automatic publication |
| PENDING or SCHEDULED | CANCELLED | Atomic conditional cancellation races with claim; 200 Job on success/already cancelled, 409 for other known states, 404 missing; no queue purge |
| FAILED | PENDING | Manual retry requires expected_retry_cycle matching the failed current cycle, then increments cycle, resets current-cycle attempts, and inserts outbox intent atomically; preserves identity, payload, and history |

A retry's available_at is measured from the persisted failure/recovery transition,
using exponential backoff: configurable 30-second base, multiplier 2, yielding
30 seconds after attempt 1 and 60 seconds after attempt 2. No jitter initially;
adding jitter is deferred. Fixed delays can synchronize retries after shared failures.
Spec 01 uses post-lock clock_timestamp() for implemented lifecycle mutations;
later transitions must follow that rule. A due
time is an earliest eligibility time, not an execution guarantee. Workers do not
hold work while sleeping through retry delays.

Transitions into PENDING establish time eligibility. The scheduler checks
available_at before promotion; immediate submission and manual retry create ready
work. Workers atomically check PENDING and remaining attempt budget without
rechecking available_at. Keep available_at for scheduling/history. Old or duplicate
messages cannot bypass the current lifecycle or attempt budget. Incorrectly setting
PENDING early is a transition bug; there is no second worker-side time guard.
A later backward clock adjustment does not undo established readiness.
State-based delivery dispositions are agreed under atomic operations below; concrete
Spec 01 implements locked authoritative classification and bounded pull/ack/close.

### Manual-retry request contract

Require expected_retry_cycle in the request and expose retry_cycle in job-status
responses. An accepted request targets that particular failed cycle. If a lost-response
retry arrives after a later cycle has failed, the stale expected value prevents an
unintended additional cycle. Conflicts report a state snapshot for client refresh.
Endpoint, successful response and validation/missing-job behavior are agreed in the API contract; concrete SQL remains open. Queue prompts need no retry-cycle/delivery-generation discriminator; current DB state authorizes claims.

### Current-cycle summary on manual retry

In the accepted manual-retry transaction, clear error, result, started_at,
finished_at, ownership_token, and lease_expires_at; reset batch completed_item_count
and its progress to zero, and attempts to zero; increment retry_cycle; set PENDING and available_at to now; insert outbox
intent. Preserve job ID, type, payload, priority, original created_at, and prior
attempt rows. The job row represents the current cycle; attempts provide history.

Set started_at on the first committed claim in the cycle and preserve it across
automatic retries. It is a claim timestamp, not a proven handler-start time.
Automatic retries preserve the batch checkpoint and progress. The latest error remains while SCHEDULED/PENDING, clears atomically on the next
successful claim or completion, and remains on exhausted FAILED jobs. Earlier
errors remain in attempt history. Terminal outcomes set jobs.finished_at; attempts record outcome_recorded_at.

## Batch execution and external actions

One batch job sequentially processes a stable ordered list, with no child jobs or
parallel execution. After each successful item, conditionally persist the completed
prefix count under current unexpired ownership. Automatic retries resume from that
count; manual retry resets it. Progress is batch-only and derived from the count.
An item can repeat if its action finishes before its checkpoint is committed.
A fully checkpointed batch still needs a valid claim to finalize its job result;
normal attempt limits remain in force.

All handlers are mocks. For a future real action that must not repeat, we assume
the receiving service honors a stable action idempotency key across retries.
Repeat-tolerant actions may simply retry. This is a documented dependency assumption,
not an exactly-once guarantee enforced by this system. Action keys are separate
from submission keys and claim tokens; batch actions need item-specific identities.
Scope across manual cycles depends on whether the requested effect is the same
logical action or an intentionally new one and remains open for real integrations.
See [batch behavior and assumptions](design-questions/04-batch-processing.md).

### Terminal timestamps

jobs.finished_at records the current cycle reaching COMPLETED, exhausted FAILED,
or CANCELLED, atomically with that transition. It stays empty during automatic
retry waits; manual retry clears it. A pre-claim cancellation has finished_at but
no started_at. This replaces the earlier provisional completed_at field name.

job_attempts.outcome_recorded_at records each attempt's success, handler failure,
or lease-expiration recovery, atomically with its finalization and matching job
transition. Cancellation creates no execution attempt; previous attempts remain
unchanged. Recovery recording time does not establish when an old process stopped.
Spec 01 uses post-lock clock_timestamp() for implemented lifecycle mutations;
later transitions must follow that rule.

## Atomic operations and ownership

| Operation | What must be checked or committed together |
| --- | --- |
| Immediate submission | Job creation and unpublished outbox intent in one database transaction |
| Manual retry | Atomically recheck FAILED and retry_cycle = expected_retry_cycle, increment retry_cycle, reset attempts to zero, apply current-cycle summary resets, transition to immediate PENDING with available_at = now, and insert outbox intent in one transaction; preserve prior attempt rows |
| Due-job scheduling | Recheck SCHEDULED and due time; transition to PENDING and insert outbox intent in one transaction |
| Claim | Recheck PENDING and remaining budget, without rechecking available_at; change to PROCESSING, increment attempts, set UUID token and lease, clear current error while preserving batch checkpoint/progress, set started_at on the cycle's first claim, and insert matching attempt row in one transaction |
| Heartbeat/progress/completion/failure | Conditional write checks PROCESSING, matching ownership token, and unexpired lease; commit associated state/result changes together; completion/failure also finalizes the matching attempt with outcome_recorded_at; terminal job outcomes set finished_at |
| Batch checkpoint | After item success, check current PROCESSING owner and unexpired lease; atomically advance a bounded completed-prefix count; no checkpoint reset on automatic claim |
| Expired-claim recovery | Recheck PROCESSING, the observed claim's token, and expired lease; invalidate ownership, finalize the matching attempt, and either schedule with backoff or mark FAILED, all in one transaction with outcome_recorded_at and finished_at if terminal; leave attempts unchanged |

After a confirmed successful claim commit, attempt queue acknowledgement before
handler execution. Retry once if safely supported for that delivery, with bounded
calls. If acknowledgement remains failed/uncertain or retry is unsupported, log it
and proceed under valid ownership/lease. Do not wait indefinitely or charge another
attempt. If safe lease validity is lost while waiting, do not execute; expiry belongs
to recovery. Successful acknowledgement is not an execution prerequisite or ownership
proof. Acknowledgement removes that delivery; it is not completion.
The committed lease supplies the crash-recovery path: recovery schedules another
attempt when budget remains, and scheduler/outbox arranges fresh delivery;
exhaustion becomes FAILED. A crash before acknowledgement can leave a duplicate.
A message reliably confirmed from committed authoritative database state to refer
to PROCESSING state is also acknowledged regardless of lease expiry, without
execution or attempt consumption. The owner's completion/failure or expired-lease
recovery supplies the outcome and any required retry path. Only the recovery
mechanism handles expired leases; message consumers do not recover or directly take
over expired claims. This separates responsibilities without requiring separate
service deployment. Uncertain own-claim commits still follow Q4 before execution.
A zero-row claim result
alone or a database error is insufficient classification. Spec 01 uses the locked
authoritative state for classification and bounded acknowledgements; the selected
client cannot safely retry ambiguous ack writes. State-based dispositions follow.

A delivery reliably confirmed as SCHEDULED is acknowledged without execution or
attempt consumption, including when its due time has passed but scheduling has
not yet run. The scheduler still performs the atomic transition to PENDING with
outbox intent. Concurrent scheduling preserves this fresh-delivery path. PENDING establishes readiness even if available_at compares as future later;
workers follow the normal claim path. No exceptional PENDING-to-SCHEDULED repair
or queue deferral based solely on that timestamp is required.

A delivery reliably confirmed from committed authoritative database state as
COMPLETED, CANCELLED, or FAILED is acknowledged without execution or attempt
consumption. FAILED is terminal for a cycle; a concurrent accepted manual retry
creates fresh outbox intent atomically, so acknowledging the observed delivery
cannot remove that new delivery obligation. Acknowledge only the received delivery,
never purge all messages by job ID. Cached status, a rejected claim alone, or a
database error is insufficient terminal-state classification. An old message may claim a newly PENDING cycle through the normal atomic claim;
the attempt uses the current DB cycle and fresh ownership token.

If a successful authoritative database lookup reliably confirms the job is absent,
log a diagnostic with the job ID and acknowledge only the received delivery. Do not
execute, create a placeholder, or consume an attempt. A DB error, cached negative,
lagging replica, or unsuitable old snapshot does not establish absence; exact
lookup uses READ COMMITTED and the job-row lock in spec 01. Optional DLQ is deferred.

Execution begins only after a successful claim commit. A separate read/check followed
by an unconditional write does not establish ownership safety. Database errors or
connection loss do not establish whether a commit succeeded; the worker's handling
of uncertainty must include verifying current PROCESSING status, the attempted
claim's ownership token, and an unexpired lease before executing. If ownership
cannot be confirmed, do not execute. Retain the token generated before the original claim. Matching current PROCESSING,
that token, and an unexpired lease confirms the existing claim without consuming
another attempt; acknowledge before handler execution as usual. Current PENDING
permits a fresh normal atomic claim with a fresh token, not execution based on a
read. A repeated conditional claim is safe; rejection alone does not identify the
owner. Never forcibly reclaim PROCESSING or count an existing claim twice.
Unresolved DB errors permit neither execution nor acknowledgement; other confirmed
states use existing disposition rules. Spec 01 implements fresh-connection job-row
locking to serialize with in-flight writes, bounded reconciliation and close-based
restoration. Verification does not replace conditional writes.

### Baseline database outage behavior

After observing DB unavailability, pause new message receives. Keep unresolved
received deliveries unacknowledged and recoverable through queue reservation/
redelivery; do not execute without confirmed ownership or treat errors as absence.
Retry DB access at a configurable fixed interval with bounded operation timeouts.
Scheduler, publisher, and recovery likewise retry their DB-dependent work.

The API returns a friendly 503 Service Unavailable when submission persistence
cannot be confirmed; it does not intentionally accept or enqueue unpersisted jobs.
An uncertain commit may already have saved the job/outbox: do not promise no job
was created, and clients retry using the same submission idempotency key. Exact
interval values, queue mechanics and uncertain-write protocols are settled above
for spec 01.
The 503 envelope and possible-commit/same-key guidance are agreed in the API contract.

### Running attempts during database outages

Pause further handler steps at cooperative boundaries when ownership-dependent DB
operations fail. Retry connectivity at a configurable fixed interval, with bounded
DB operation timeouts. Bound the current attempt's waiting by the earlier of its
configured maximum outage wait or loss of safely established lease validity.
Configuration cannot extend ownership. Initially configure through environment
settings, using the spec 01 names/defaults and conservative local budget above.

Resume only after conditional confirmation of valid ownership/lease; connection
success alone is insufficient. Completed local results use the same bounds and
conditional finalization. In-flight actions may not be interruptible or reversible.
On giving up, stop the attempt locally; the worker process stays alive and may keep
reconnecting. Do not revive expired leases or perform expiry recovery in the consumer;
only recovery schedules or exhausts expired claims. Uncertain write outcomes still
need reconciliation. An admin dashboard is not added to scope.

Outbox publication crosses two systems and is deliberately not an atomic database
operation. Publish first, then mark the record published. A crash between those
steps may repeat publication. Recovery schedules future work; the scheduler later
creates its publication intent. Scans alone confer no right to mutate a job: each
transition must recheck its conditions atomically.

## System invariants

- Database state determines execution eligibility; queue delivery alone does not.
- Competing claims cannot both acquire the same currently eligible job state.
- Every committed claim consumes one attempt, including a crash before the handler.
  Failed claims consume none; failure/recovery never charges an attempt twice.
- Each committed claim has one matching attempt record; job outcome transitions
  and attempt finalization commit together. Preserve prior attempts across manual retry.
- Only the current, unexpired owner can apply attempt-owned database updates.
- Recovery of an expired claim invalidates that ownership. A later claim has a new token.
- SCHEDULED work cannot be claimed; scheduler promotion checks its due time.
  PENDING establishes time eligibility, which workers do not reevaluate.
- Initial immediate work and scheduler-created PENDING work commit publication intent
  with the corresponding state transition.
- Automatic exhaustion ends in FAILED without automatic republication. An explicit
  manual retry can grant a fresh cycle using the stored max_attempts (initially 3) on the same job; the budget
  limits a cycle, not lifetime execution. The atomic FAILED plus expected_retry_cycle
  precondition prevents a repeated request from authorizing another cycle. A stale
  cycle or ineligible known job returns 409 Conflict with current cycle/status;
  earlier successful responses are not replayed.

## Known limitations and unresolved contracts

A committed claim can consume budget before the handler runs, possibly exhausting
all attempts without useful work. This is an accepted gap with optional refinements,
not a reason to refund attempts based on missing telemetry. See
[attempt-accounting gap](design-questions/03-retry-policy.md#known-gap-an-attempt-can-be-consumed-before-handler-execution).

Leases and UUID tokens reject stale database writes but do not guarantee that only
one process is physically executing, or that an external action happens exactly
once. A paused worker can resume after takeover. For non-repeatable external actions we assume provider-supported stable action
idempotency; this is not an implemented guarantee in our mock handlers.

The outbox retries outstanding publication intent; it does not repair prompts lost
following confirmed queue acceptance and outbox completion. Such loss can leave a
job PENDING indefinitely. Automatic repair is explicitly out of current scope;
its design is preserved in the [delivery-loss backlog](nice-to-have/pending-delivery-repair.md).

Remaining contracts and resolved protocol references:

- [Q1: unclaimable messages](open-design-questions.md#q1-what-happens-to-a-queue-message-when-its-job-cannot-be-claimed): state dispositions and concrete spec 01 classification/ack/redelivery mechanics resolved above.
- [Q2: scheduling mechanics](open-design-questions.md#q2-should-delayed-retries-and-initially-scheduled-jobs-share-one-scheduling-path): shared path and maintenance placement agreed; polling and concurrency mechanics open.
- [Q4: uncertain claim commit](open-design-questions.md#q4-what-should-a-worker-do-if-it-cannot-tell-whether-its-claim-committed): serialized token/lease verification, bounded retries and delivery mechanics implemented in spec 01.
- [Retry topic](design-questions/03-retry-policy.md): database clock semantics, history retention/presentation and remaining constraints open; attempt layout and current Job/manual-retry responses/error shape agreed; jitter deferred.
- [Batch topic](design-questions/04-batch-processing.md): input/result and progress contracts agreed in API contract; size limits, history snapshots and future external key scope remain open.
- [Recovery topic](design-questions/02-worker-crash-recovery.md): lease/heartbeat defaults and maintenance placement agreed; bounded DB/local tracking and basic shutdown implemented in spec 01; recovery
  and future real external-effect details remain later work.
- [Assignment plan](assignment-plan.md): specs 00/01 settle tooling, queue/idempotency
  protocols and their seams; later-milestone scope/protocols remain planning.

## Priority fairness scope

Initial policy gives automatic and manual retries no priority boost; preserve
original submitted priority and enforce retry eligibility separately. Use built-in
equal-priority FIFO where provided without restoration or guaranteed tie order across
retry/duplicate/redelivery/concurrent claims; no guaranteed original-age position. Initial policy uses strict submitted priority within the agreed outbox and available-
queue scope. Sustained higher-priority traffic may starve lower-priority jobs.
Priority aging and weighted fairness are explicitly deferred; no promotion based on
waiting time initially. See [deferred aging](nice-to-have/priority-aging.md).

## Reasoning behind the current design

1. [Database authority, outbox, and claims](design-questions/01-job-source-of-truth.md).
2. [Leases, heartbeats, and ownership tokens](design-questions/02-worker-crash-recovery.md).
3. [Attempt counting and recovery rescheduling](design-questions/03-retry-policy.md).

4. [Batch checkpoints and external-action assumptions](design-questions/04-batch-processing.md).

## Deferred assignment features

Nice to Have features wait until mandatory requirements are complete and time
allows. [DLQ for poison messages](nice-to-have/dlq.md) records candidate cases and
future design work; it is not part of the implemented or agreed delivery protocol.
Baseline confirmed-missing-job handling is diagnostic logging plus acknowledgement;
Q1 concrete baseline delivery mechanics are resolved in spec 01.

## Agreed public API contract

User accepted the complete [API contract](design-questions/09-api-contract.md), which
contains the exact examples, fields and validation rules. JSON, UUID IDs, lowercase
enums, aware UTC timestamps; reject unknown fields/invalid types with 422, no implicit
string-to-number coercion. Nullable fields are present; ownership/lease internals private.

| Route | Agreed response |
| --- | --- |
| POST /jobs | 201 Job and Location for new durable work; 200 current Job for matching key |
| GET /jobs/{id} | 200 Job; 404 missing |
| GET /jobs | 200 items/limit/offset/next_offset |
| POST /jobs/{id}/cancel | 200 Job after conditional cancellation or if already cancelled; 409 other known states |
| POST /jobs/{id}/retry | 200 reset Job; required positive expected_retry_cycle, 409 stale/ineligible |
| GET /health | Existing 200 healthy/degraded or 503 unavailable, agreed diagnostic JSON |
| GET /health/live | 200 status=alive, dependency-free |

Submission type/payload required, priority 1–3 default1, scheduled_at optional/null;
past/equal time is immediately pending, future scheduled. No public budget override.
Payload/results: email to/subject/body => message_id; webhook url/data => status_code;
report report_type/parameters => file_url; batch 1–10 opaque JSON-value items => total_items/
processed_items. All actions mocked; see linked contract for required fields/validation.
Job includes payload, status, priority, attempts/max_attempts/retry_cycle, progress,
result/error, available_at and lifecycle timestamps. updated_at is omitted from all Job responses; no
last-modification field/column is added. Non-batch progress null; batch
completed_items/total_items/percent, rounded to two decimals; result only after success.
Safe execution error code/message, distinct from HTTP error code/message/details.

List optional single status/type with AND, limit1–100 default20, offset>=0 default0,
fixed created_at DESC,id DESC. Full Job rows, fetch one extra to determine next offset,
no total. Accept shifting pages under concurrent changes. Cancel no body, only
pending/scheduled eligible, finished_at set atomically. Retry retains existing cycle
precondition/reset/outbox invariants; responses are snapshots, not physical start guarantees.
HTTP 422 validation_error includes field issues, 404 missing, 409 conflicts, 503
unavailable/unconfirmed persistence (same-key guidance/possible commit), safe500.
Diagnostic health503 uses health JSON instead. Durable submission can succeed with
broker unavailable. Health fields/nulls/count semantics follow linked contract and
existing bounded-check policy. General body/string limits are an accepted interim
gap. Spec 01 implements atomic comparison/SQL clock protocols and physical schema/
indexes; diagnostic query/probe mechanics and later routes remain future work.

## Input validation refinement

Email to uses Pydantic EmailStr; webhook url uses HttpUrl including HTTP(S) syntax
and its standard 2083-character maximum. Native validation locations/messages feed
the agreed 422 issue envelope. No handwritten email/URL checks or reachability tests.
Batch payload.items is an array of 1–10 arbitrary JSON values with no per-item content
or object-shape validation, superseding the earlier object-only rule. Checkpoints
use array position. Remaining general body/other string limits are separate; no
implementation authorized. See [API refinement](design-questions/09-api-contract.md#validation-refinement-pydantic-and-mock-batch-scope).

## Spec 00 environment baseline

Setup-only version/client/tooling unknowns above are superseded by
[the selected tooling record](specs/00-tooling.md): Python 3.15.2, PostgreSQL 19.0,
RabbitMQ 4.4.1, Psycopg 3.3.9, aio-pika 10.2.3, FastAPI/Pydantic, uv and Yoyo.
Use native priority 1–3 unchanged; quorum queue, disabled delivery limit,
reject-publish overflow, no TTL/length cap, persistent mandatory confirmed
publication. Spec 01 now implements the application protocols and persistence interface.
Only disposable environment probes are implemented by spec 00.

## Spec 04 implementation protocols

The user directly requested spec 04 implementation on 2026-12-03, authorizing its
D1–D6 and verification scope and superseding earlier recovery-deferred statements.
Maintenance now supervises independent publisher, due scheduler and recovery tasks.
Its Compose startup requires migrations/PostgreSQL, without RabbitMQ readiness.
Recovery scans at most 20 expired PROCESSING id/token hints ordered expiry/id every
configurable 5s. Each hint gets a separate transaction: job lock, DB wall-time sample,
then exact token/status/expiry recheck. Atomically resolve matching unresolved
job/cycle/attempt history as lease_expired, record safe error and transition to
SCHEDULED with existing backoff or FAILED on stored-budget exhaustion. Attempts are
neither incremented nor refunded; checkpoints and started_at survive. Recovery
creates no intent; scheduler alone later promotes eligible work. Invalid history
rolls back and fails the maintenance role visibly.

Observed DB failure pauses local progression. Uncertain renewal retains the original
token and confirmed monotonic deadline, then serializes fresh ownership inspection
with the original transaction before resuming. The per-attempt outage wait starts
at the first observed failure and cannot outlive confirmed local ownership; failed
probes cannot restart it. Unexpected heartbeat/action failures cancel siblings and
surface as process failures. Idle workers keep reconnecting. Configuration requires
heartbeat interval plus DB operation timeout to leave the lease safety margin.
Shutdown stops new receives/claims, resolves in-flight claim results and renews active
work through bounded drain; abandoned claims remain charged for recovery. Broker
interruption does not prevent DB-only housekeeping or a valid already-claimed action.
No schema changes, exactly-once effects, maintenance replication/health expansion,
PENDING prompt repair or report/batch execution are included.

## Spec 05 implementation — reports and resumable batches (2026-12-03)

The direct implementation request supersedes the spec 05 draft handoff; expanded
verification seams and bounded item controls were explicitly approved separately.
All four validated types now share submission/idempotency/scheduling/outbox paths.
Batch INSERT initializes completed_item_count=0 atomically; non-batch stays NULL.
No migration, dependency or endpoint is added.

Mock reports wait uniformly 3–5s and return a mock file URL; no file exists by this
contract. Batches process stable ordered opaque values sequentially with 0.2s per
item, starting at the durable prefix. `Store.checkpoint(id,token,expected)` locks the
job before DB wall time, permits only N→N+1 or same-owner confirmation of N+1, and
returns confirmed/lost. `reconcile_checkpoint` takes the same fresh lock and can
also return retryable for N. Both require current unexpired PROCESSING ownership.
Invalid type/bounds are rejected; inconsistent retained prefixes fail visibly.
Checkpointing changes no lease, lifecycle, result, history or claim budget.

After write uncertainty the live worker retains the completed action and its
expected prefix. It pauses progression, serializes reconciliation with the original
transaction and retries only the write if the same unexpired owner remains at N.
A later owner or cycle cannot supply confirmation. Existing readiness, heartbeat,
watchdog, outage and local lease bounds supervise item actions, writes and finalization.

Completion locks the same job, rejects incomplete batches, and derives a full batch
summary from immutable payload length. It never advances the prefix. Separate last
checkpoint and completion commits preserve 100%-before-finalization states. Recovery
preserves progress and charges each replacement claim, including finalization-only
claims; exhaustion yields FAILED even at 100%. Manual reset starts at zero while
retaining history; waiting cancellation preserves progress. No attempt checkpoint
snapshots, item rows or public attempt endpoint. Action/checkpoint-gap repeats and
future provider idempotency remain explicit limitations; spec 06 is untouched.

## Spec 06 planning handoff — 2026-12-03

[Spec 06](specs/06-operate-and-submit-the-system.md) is drafted from the verified
spec 05 baseline. Existing health/presence contracts remain agreed; D1–D6 operational
mechanics, retention choice and expanded verification are unaccepted proposals.
The resume pointer starts review with presence supervision. This handoff does not
add implementation authorization or settle the surfaced worker-total discrepancy.

## Spec 06 implementation resolution — 2026-12-03

The user requested implementation and approved D1–D6 plus the expanded real-service
seams/controls, superseding the historical draft-only handoff above. A single
supervised presence writer serializes periodic and mode-triggered reports per worker
UUID. UPSERT preserves started_at; DB wall time refreshes last_seen_at, mode and
current_job_id. Ownership renewal and availability-before-receive remain separate.
Presence writes own a private autocommit socket closed before query cancellation;
expected failures retry, unexpected reporter failures terminate the role. Stop wakes
a draining report; idle exit allows at most 0.2s best-effort reporting inside the
existing drain deadline. It never returns to idle after observing stop.

Follow the exact API fresh idle/busy/draining model, without the older prose's extra
worker total. Fresh means DB age strictly below configured staleness (10s report,
30s stale defaults, validated interval < staleness). Retain stale rows and restrictive
attempt-worker history references; no deletion/index/retention feature is added.

Diagnostic health uses one shared five-second collection per API process with no
historical cache. One transient child owns read-only DB connections and a passive
broker connection; it emits completed sections independently, then is killed/reaped
at deadline if unfinished. This isolates Psycopg cancellation cleanup from HTTP.
Reaping retains the collection slot; concurrent cleanup callers promptly receive
unknown sections. There is no driver cleanup task accumulation or automatic broker
reconnect. The cost is subprocess startup/transient connections per collection.
Use 1s SQL/lock and 2s connection limits, and broker 2s envelope/1s passive query/1s
close, under the five-second parent budget. No queue declaration/repair is performed.
Response reasons and exact status precedence are documented in the API topic.
Compose probes only dependency-free liveness, so diagnostic degradation does not
cause dependency-driven API restart. Presence never authorizes execution.

All application roles emit explicit JSON event fields and available job/worker/
attempt context. Safe unexpected diagnostics retain exception type and stack
locations, excluding exception messages, locals, payloads, credentials and keys.
Uvicorn, third-party clients and service logs are separate unnormalized streams.
Final regression, startup/restart and cleanup evidence belongs to spec 06.

Presence ordering also covers uncertain server completion: confirm a DB wall-time
sample before sending the UPSERT, then update only if that sample is newer than
the stored last_seen_at. Closing a socket alone does not prove server rollback.
This prevents a delayed busy report from replacing a newer idle/draining report
without a new column or migration. The extra read costs one round trip. As with
leases/freshness, this assumes a reasonably synchronized DB wall clock; clock
correction is not a separate operational feature in this assignment.


Spec 06's fresh complete gate passed at source `0de6aa1`: 126 tests, pinned checks,
listing/diagnostic query plans, all earlier composed journeys, production contextual
logs, retained restart and independent owned cleanup. See its completion record
for the acceptance map, review fixes, commands and finite limitations. All required
milestones are closed; optional/deferred features remain outside delivered scope.

## Job Log model — structured output only

Agreed 2026-12-04: use a structured Job Log model for logging, emitted through the
existing JSON process output. Do not plan or implement application-owned log
persistence: no job_logs table, database logging handler, storage pipeline,
retention system or persisted-log retrieval API. This supersedes the earlier
PostgreSQL storage proposal and all pending persistence planning.

Logging remains best-effort diagnostic output; failures must not roll back job
transitions, change business outcomes or cause action replay. Jobs and
job_attempts remain authoritative. Docker/runtime collection of stderr remains
external to the application. The accepted JobLog model is implemented for
job-associated output, with UUID job_id, info/warning/error level, message, safe metadata and UTC timestamp.
Existing event/severity and top-level context are retained for compatibility.
Messages use stable event names. Non-job operational records keep their format.

See [job-log discussion](design-questions/11-job-logs.md).


## Gap implementation work — 2026-12-04

User explicitly authorized two-worker proof, runtime timeouts, poison-message DLQ
and local Compose autoscaling, in that order, with material policies still requiring
agreement. This supersedes earlier handoff-only/deferred authorization statements
for these tasks, without accepting their proposals. Two-worker proof uses existing
production execution and approved HTTP/Store/Broker/process gates; targeted check
passed with two held owners and one successful attempt per job. Full isolated
gate exited 0 (`queuekit-spec06-6eb58ed01819`): 129 tests in 304.92s, Ruff, query
plans, spec 01–06 Compose journeys/restart and independent cleanup. Timeout policy is
now accepted; DLQ and autoscaler decisions remain open. No persisted Job Logs.


## Agreed runtime timeout policy — 2026-12-04

User accepted a global positive finite per-attempt 60s default execution allowance
(`QUEUEKIT_JOB_TIMEOUT_SECONDS`), starting at owned execution after claim/ack. Use
monotonic elapsed time; include actions, batch checkpoints and outage pauses, but
exclude queue waits, backoff and final saving/reconciliation. All batch items share
the allowance; retries get a fresh allowance and resume the durable prefix. Expiry
cancels cooperative execution and uses the existing conditional failure path with
`execution_timeout`, attempt outcome `failed`, ordinary backoff/exhaustion and no
refund. Lease/token authority, uncertain-write reconciliation and shorter drain/
ownership bounds remain intact. Finalization uses existing bounds and may finish
after the execution deadline. No API/schema change, hard CPU isolation, whole-job
deadline or external-effect reversal. Implementation and complete isolated
verification passed; see timeout completion evidence below.


## DLQ classification agreement — 2026-12-04

User accepted immediate quarantine only for malformed job-ID prompts and jobs
reliably confirmed absent by PostgreSQL. Ordinary failures, execution timeouts and
exhausted FAILED jobs use existing DB retry/history. Dependency errors do not
classify poison. This supersedes baseline log/ack for those two poison cases once
the feature is implemented. User also accepted persistent mandatory confirmed
republish to separate durable quorum `<work-queue>.dlq` before original ack;
uncertainty keeps original recoverable and post-confirm crash may duplicate
quarantine. Existing work-queue arguments remain unchanged for retained-queue
compatibility. Storage is accepted: original bytes plus allowlisted reason/source
queue/UTC time/worker/original priority, no arbitrary-header copying or raw-body
normal logs. Quarantine limits: 1,000 ready messages or 10 MiB body bytes,
reject-publish, no TTL/eviction, with possible slight in-flight overshoot. Failed or
oversized handoff retains original and may delay consumption. CLI scope is accepted:
bounded metadata/size/digest inspection with raw-byte opt-in, explicit discard-next-N,
no redrive/API/UI. Inspection returns reservations and may reorder; discard targets
current next entries, not a snapshot. User accepted the bounded test-only transport
post-confirm/pre-ack gate and real-service/CLI/restart verification scope; source
still uses baseline dispositions until implementation.


## Autoscaling explicitly deferred — 2026-12-04

User redirected the initial four-task scope: do not implement autoscaling in this
session. No controller/actuator policy, source, controls or tests were added. The
host-side Compose controller proposal remains unaccepted in the scaling topic.
Manual `--scale worker=2` support and its concurrency proof stand independently.


## DLQ implementation deferred to a new session — 2026-12-04

User explicitly redirected current scope to specification only: do not implement
DLQ here; let a new session implement it. Accepted policies/seams remain agreed
future behavior and are consolidated in [the handoff](gap-tasks/dlq.md). No DLQ
runtime, tests, CLI or topology has been added. Current source still log/acks
malformed and authoritatively missing prompts. This supersedes earlier plans to
implement immediately after timeout verification.


## Runtime timeout completion evidence — 2026-12-04

Full isolated gate exited 0 in `queuekit-spec06-990e6d269994`: 140 tests in 403.71s,
Ruff lint/format (59 files), query plans, all earlier Compose journeys/restart,
renewable action timeout/successful retry and independent success/failure cleanup.
Eleven targeted timeout checks also passed (8 in 58.22s, 3 in 27.27s) after initial
red/green; see [timeout record](nice-to-have/job-timeouts.md#completion-evidence--2026-12-04).
Runtime/test source unchanged after gate. No frontend checks rerun. DLQ/autoscaling
remain unimplemented by explicit deferral; DLQ specification/seams are agreed.

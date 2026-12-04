# Design Decisions

## Dashboard extension: test workload burst and health stream

User accepted a one-time server-generated mix of ordinary mock jobs, with
explanatory UI copy, to help reviewers observe backlog and worker behavior.
Use normal submission and durable job/outbox publication. This demonstrates
processing behavior; it does not measure concurrent HTTP submission capacity.
User subsequently authorized Vue 3/TypeScript/Vite/Tailwind implementation.
`POST /workloads` accepts 1–100 jobs, creates ordinary jobs/outbox intents and a
durable receipt atomically, and uses a UUID request ID to replay the same job IDs
or reject changed input. A fifth receipt table is the cost of all-or-nothing,
retryable bursts; no separate generator lifecycle or partial acceptance is needed.
The 100-job bound keeps this inside the existing bounded transaction model.

Health SSE shares one subscriber-driven sampling loop per API process, reuses
the existing health collector and retains only the latest frame per slow client.
This avoids one polling loop/probe per browser and unbounded event buffering.
SSE is latest-state delivery without durable replay. Job polling stays separate.
Same-origin proxies serve production (Nginx) and development (Vite), avoiding an
additional CORS contract. See [client discussion](docs/design-questions/10-client-app.md).

Architectural decisions are recorded as agreed. Spec 00–03 implementation records
below supersede earlier pending protocol statements; later-milestone details remain
open where indicated.

## 1. Job Pickup Strategy

- Approach chosen: database-authoritative job lifecycle; queue messages carry job IDs.
  Persist each new job and its publication intent in one transaction using an outbox.
  Workers execute only after an atomic conditional database claim commits.
- Why: publication intent survives API crashes; conditional claims prevent competing
  deliveries from independently starting the same currently eligible job.
- Trade-offs: an outbox table and retrying publisher, duplicate publication, and a
  database claim per delivery. Exactly-once external effects are not guaranteed.
- Successful-claim acknowledgement: acknowledge after confirmed database claim
  commit, before handler execution. If it fails, retry once when safely supported,
  using bounded calls; otherwise log and proceed under valid ownership/lease. Ack
  success is not an execution prerequisite; expiry still prevents execution. No
  extra attempt is charged for acknowledgement failure. The lease supplies recovery;
  budget permitting, recovery/scheduler/outbox arranges fresh delivery. This avoids
  holding a queue reservation during execution. Pre-handler crashes still consume
  the attempt; acknowledgement does not mean completion.
- PROCESSING delivery: acknowledge after reliably confirming committed PROCESSING
  state regardless of lease expiry; do not execute or consume
  an attempt. Existing ownership/recovery supplies the outcome and any retry path.
  This avoids repeated delivery while the owner is healthy. A rejected claim alone
  or database error is insufficient classification; exact queries remain open.
- SCHEDULED delivery: acknowledge once reliably confirmed, without execution or
  attempt consumption, even if already due. Scheduler promotion to PENDING creates
  fresh outbox intent atomically.
- Time eligibility: transitions into PENDING establish readiness. The scheduler
  checks available_at before promotion; immediate submission/manual retry create
  ready work. Workers atomically check PENDING and remaining budget without another
  available_at check. Keep that timestamp for scheduling/history. This avoids a
  redundant gate and clock rollback undoing readiness, accepting that premature
  PENDING from bugs/manual edits is not blocked again at claim time. No exceptional
  repair or queue deferral based solely on a PENDING timestamp is required.
- Terminal-state delivery: reliably confirmed committed COMPLETED, CANCELLED, or
  FAILED permits acknowledging only the received delivery, without execution or
  attempt consumption. Concurrent manual retry independently creates fresh outbox
  intent. Never purge by job ID, which could remove new-cycle messages. Old messages may
  claim a new PENDING cycle through the normal atomic claim.
- Missing job: after a successful authoritative lookup reliably confirms absence,
  log a diagnostic with the ID and acknowledge only that delivery. No execution,
  placeholder creation, or attempt consumption. DB errors and stale negative reads
  do not prove absence. Optional DLQ behavior is documented and deferred until
  mandatory requirements are complete and time allows.
- Old messages remain usable job-ID prompts. Claim current PENDING state and budget
  atomically, recording the current DB cycle and a fresh ownership token. No message
  cycle/delivery generation is needed for lifecycle safety; priority policy is agreed
  in section 3, with concrete transport mapping/receive mechanics still open.
- DB outage: pause new receives and preserve unresolved deliveries unacknowledged
  for redelivery. Retry DB access at a configurable fixed interval with bounded
  operation timeouts. Return a friendly 503 if submission persistence cannot be
  confirmed; do not intentionally accept unpersisted work. An uncertain commit
  may have created the job; clients retry with the same idempotency key.
- Post-publication delivery loss: explicitly defer automatic PENDING repair to
  prioritize specs and implementation. A lost prompt after confirmed acceptance
  can leave a job PENDING indefinitely. Preserve future design in the
  [dedicated backlog](docs/nice-to-have/pending-delivery-repair.md); no repair loop,
  timestamps, cooldown or extra tests are required for initial delivery.
- Transport durability: retain the selected durable RabbitMQ quorum queue and data
  volume for ordinary restarts. No broker HA or zero-loss promise for abrupt host/
  power failure, disk loss or deleted volumes. The earlier hypothetical ephemeral
  fallback depended on deferred repair and is not part of the selected topology.
- Publication acceptance: mark outbox published only after confirmation that the
  intended queue/storage accepted the prompt under selected configuration, with
  routing validation where needed. Local send alone is insufficient; no universal
  per-message fsync/replication requirement. Failed/uncertain outcomes retain intent
  for retry (duplicates possible); loss after confirmed acceptance is an accepted
  limitation under the scope decision above. Exact
  product/client mechanics remain open.
- Retention: no intentional waiting-prompt TTL or idle-queue expiry/deletion
  initially, except empty unreferenced queue definitions may disappear/recreate
  without expiring/losing waiting prompts. Retire prompts through individual delivery
  disposition. No unlimited
  storage or retention-after-ack guarantee. Mandatory product limits require review.
- Capacity: no intentional overflow drop/eviction; prefer rejection/backpressure
  with bounded publisher waits and retain outbox intent on failure/uncertainty.
  No numerical capacity target or new admission policy. Confirmed DB submissions
  may succeed while transport is blocked; backlog growth and resource exhaustion
  remain limitations. Essential product settings are still open.
- Unresolved delivery recovery: leave delivery unacknowledged; use transport-managed
  restoration after a configurable period, allowing earlier restoration on detected
  disconnect. Other workers still use normal DB claim/classification. Prefer built-in
  recovery; actual mechanism/settings remain open. The accepted RabbitMQ returned-
  priority exception applies; redelivery does not charge business attempts or
  permit reclaiming PROCESSING.
- Open: pinned versions/client/configuration, concrete classification/acknowledgement
  mechanics and remaining claim/delivery protocol. State-based dispositions and
  bounded acknowledgement-failure behavior are agreed above.
- Detailed discussion and diagrams: [source of truth](docs/design-questions/01-job-source-of-truth.md).

## 2. Worker Crash Recovery

- Approach chosen: renewable database leases with heartbeats and a fresh UUID
  ownership token per claim, held on the job row and in worker memory.
- Why: expired ownership allows recovery; conditional writes reject stale workers.
  Ownership and lease checks occur atomically within heartbeat, progress, completion,
  and failure/retry updates, rather than a separate read/check/write sequence.
- Uncertain claim commit: a connection error proves neither commit nor rollback.
  Before executing, verify PROCESSING status, this attempted claim's token, and an
  unexpired lease; if ownership cannot be confirmed, do not execute. Retain the
  pre-generated token to recognize the existing claim without counting another
  attempt. PENDING permits a fresh normal atomic claim with a fresh token. Never
  force-reclaim PROCESSING. Confirmed ownership uses normal acknowledgement before
  execution; unresolved DB errors remain unacknowledged. Exact verification/locking,
  in-flight transaction serialization, bounded reconciliation, and queue mechanics
  remain open.
- Recovery exclusively handles lease expiry. Message consumers acknowledge confirmed
  PROCESSING deliveries without opportunistic recovery or direct takeover, including
  expired claims. This is a responsibility boundary, not a separate-service mandate.
- What happens if a worker crashes mid-job: heartbeats stop; recovery conditionally
  rechecks expiration and current ownership, invalidates the old claim, and records
  its outcome without incrementing attempts. With budget remaining it sets SCHEDULED
  and a future available_at; exhaustion becomes FAILED without automatic publication.
  A scheduler makes due jobs PENDING and inserts outbox intent in one transaction.
  A later claim gets a new token; the former token cannot update the job.
- Trade-offs: heartbeat writes, recovery coordination, and timing configuration.
  External actions can still repeat; these checks do not guarantee exactly-once effects.
- Running-attempt DB outage policy: pause at cooperative boundaries and retry DB
  access at a configurable fixed interval. Wait only until the earlier of the
  configured outage-wait limit or loss of safely established lease validity.
  Resume after conditional ownership confirmation; configuration cannot extend a
  lease. Use environment settings initially; names/values remain open. In-flight
  actions may finish despite cancellation. Stop attempts locally, keep the worker
  alive, and leave expired claims exclusively to recovery. Admin UI is not in scope.
- Open: timing, recovery placement, and delivery protocol. Crashes consume the
  attempt already counted by the committed claim; recovery does not increment again.
- Detailed discussion and diagram: [worker recovery](docs/design-questions/02-worker-crash-recovery.md).

## 3. Priority Queue Implementation

- Application priorities: integers 1–3, default 1 (lowest); higher is more urgent.
  Preserve distinct levels and urgency in transport mapping; exact mapping is open.

- Agreed: higher-priority next pickup without interrupting already claimed/running work; this avoids general handler interruption/resumption machinery.
- Outbox publication should select higher-priority outstanding work first without increasing polling frequency. Break equal-priority outbox ties by intent creation time ASC then stable unique
  intent ID, before bounded batch selection. New retry intents use
  new intent age; no original-job-age advantage. Polling/batching values remain open.
- Queue dequeue must prefer higher-priority available prompts. Normal publication delay is explicitly accepted: lower-priority queued work may be claimed before a higher-priority job is published. No global ordering across all DB PENDING work is promised. Receive only when idle and ready to claim/execute, one prompt at a time; no local
  waiting buffer or receives while executing, DB-paused or draining. Priority applies
  at transport selection/reservation; later arrivals do not displace selected work.
  Concurrent DB claim commits/handler starts/completions may reorder. Exact receiving
  mechanism remains open.

- RabbitMQ selected with explicit native returned-message ordering exception:
  ordinary fresh work uses priority, but returned low-priority prompts may precede
  available higher-priority prompts. Supersedes earlier unconditional returned-
  priority requirement. No application retry boost or frequency/duration bound.
  User's sub-percent/1% expectation is unmeasured, not a guarantee. Disclose the
  exception to literal unconditional priority in the brief; verify failure paths.
- Chosen for transport fit and user's setup/routing/learning preference. Redis
  multi-queue requires custom reservation/recovery; BullMQ adds lock/stall lifecycle
  adaptation; Beanstalkd adds another ecosystem/client to validate. No universal
  product ranking implied. Starting topology agreed: one local RabbitMQ node, one durable quorum work queue
  shared by all priorities/workers, retained data volume; no broker HA. Configuration
  tuning can follow. Versions/client and essential settings remain open.
- Priority aging/fairness is explicitly deferred. Strict base-priority selection initially accepts possible low-priority starvation under sustained higher-priority traffic; aging is a more-time improvement.

- Automatic and manual retries retain original priority with no boost; backoff controls eligibility independently. Configurable retry ordering/UI remains future work. Equal-priority policy: use built-in FIFO where provided without custom restoration
  or a guaranteed tie order across retry/duplicate/redelivery/concurrent claims.
  No original-age position guaranteed for retries; surviving old prompts remain usable.
  Outbox ties use intent creation time then stable unique intent ID.

## 4. Retry Backoff Strategy

- Attempt accounting agreed: atomically check the budget and increment attempts
  with each committed claim. Default budget: three attempts per cycle, including the
  initial attempt. Rejected claims consume none; failure/recovery does not count twice.
- Known gap accepted: a crash after claim commit but before handler invocation
  consumes an attempt without executing the handler. Repeated crashes can exhaust
  the budget without useful work. Do not infer non-execution or refund budget from
  a missing heartbeat or missing logs.
- Possible refinement, if time allows: reduce work between claim and handler start;
  evaluate separate bounded budgets only if their added complexity is justified.
  These refinements are not committed implementation scope.
- Rescheduling agreed: persist exponential backoff from the recovery/failure
  transition as available_at, waiting in SCHEDULED. Initial future jobs and delayed
  retries share the scheduler's atomic due-job transition to PENDING plus outbox
  insertion. Recovery and scheduling need not be separate deployed services.
- Timing agreed: configurable 30-second base with multiplier 2, giving 30 seconds
  after attempt 1 and 60 seconds after attempt 2, measured from the persisted
  failure/recovery transition. Attempt 3 exhaustion has no automatic retry.
- No jitter initially; adding it is deferred. Accepted cost: jobs failing together
  can retry together and create a load burst. Distribution/bounds remain undesigned.
- History agreed: separate job_attempts rows preserve each committed claim and its
  outcome across retries. Create the row with the claim transaction and finalize it
  with the matching job outcome transaction, retaining ownership checks. This adds
  a table and coordinated writes in return for clear diagnostics and future user
  transparency. LEASE_EXPIRED does not establish a physical execution-end time.
- Manual retry agreed: a FAILED job receives a fresh cycle using the stored max_attempts (initially 3), keeping
  the same ID and payload and all prior attempt rows. Atomically increment retry_cycle,
  reset current attempts to zero, make PENDING immediately, and insert outbox intent.
  Attempt rows include cycle and within-cycle number. The automatic budget is per
  cycle, not lifetime; every extra cycle requires an explicit manual retry.
- Repeated manual-retry requests: require expected_retry_cycle and atomically check
  it with FAILED status before the transition. Expose retry_cycle in status responses.
  A known job with a stale cycle or ineligible status returns 409 Conflict with its
  current cycle/status. This prevents delayed duplicates authorizing a later cycle;
  it does not replay the original response. Queue prompts need no cycle/delivery generation for lifecycle safety.
- Manual-retry summary resets agreed: clear error/result, started_at/finished_at,
  token/lease; set batch checkpoint/progress and attempts to zero and available_at to now, atomically
  with the new cycle and outbox intent. Preserve ID, type, payload, priority,
  created_at, and previous attempts. started_at is the first committed claim of the
  current cycle, preserved through automatic retries and cleared by manual retry.
- Automatic-retry error summary agreed: retain latest failure through SCHEDULED
  and PENDING; clear it in the next committed claim while preserving batch checkpoint
  and progress. Keep final error on exhausted FAILED; clear on completion. Historical
  errors stay in job_attempts; rejected claims do not change the summary.
- Terminal timestamps agreed: jobs.finished_at records COMPLETED, exhausted FAILED,
  or CANCELLED for the current cycle; automatic retry waits leave it empty and manual
  retry clears it. job_attempts.outcome_recorded_at records each attempt's success,
  failure, or lease-recovery finalization. Commit timestamps with the corresponding
  outcomes. Recovery recording time is not proof of physical execution-end time.
- Open: database clock semantics, history retention/API exposure and remaining
  constraints, scheduler polling/locking and concrete queue acknowledgement mechanics.
  Attempt layout, scheduler placement, state-based dispositions and current-job/
  manual-retry HTTP/error contracts are agreed.
- Detailed discussion: [retry policy](docs/design-questions/03-retry-policy.md).

## 5. One Thing I Would Do Differently With More Time

To be recorded from actual implementation trade-offs before submission.

## 6. Batch Checkpointing and External-Action Assumptions

- One batch job processes an ordered list sequentially; items have no child-job
  lifecycle. Persist completed_item_count after successful items with ownership
  checks. Batch-only progress is derived from that count.
- Automatic retries resume the saved prefix; manual retry resets it. This costs
  one conditional checkpoint update per item. Work can repeat between action
  success and checkpoint commit; checkpoints do not guarantee exactly-once effects.
- All handlers are mocks. For future real actions that must not repeat, assume
  receiving-service idempotency using stable logical-action keys; repeat-tolerant
  actions may simply retry. Provider support is an assumption, not our guarantee.
- Open: concrete input limits, checkpoint history snapshots and real action-key scope
  across manual cycles. Payload/result, empty-list rejection and public progress
  contracts are agreed below.
- Details: [batch processing](docs/design-questions/04-batch-processing.md).

## Worker topology and status reporting

- Independent workers pull queue prompts and claim in the DB; no central assignment manager initially.
- One active job per worker process; more processes provide parallel execution.
- Each process uses async supervision, heartbeat tasks, and handlers. This fits mock I/O waits without handler-thread coordination. Blocking code can stall heartbeats; use yielding operations, with targeted thread offload or processes only if actual workloads require them. Stopping remains cooperative.
- Job heartbeats renew authoritative DB leases. Separate DB worker-presence records track idle/busy/draining reports and last-seen times, including idle workers.
- Worker IDs link attempts and logs; claim tokens retain ownership authority. Presence is observational and may be stale.
- Health/statistics read job counts and attempt outcomes from DB, worker presence from the registry, and transport depth/availability from the broker. Queue depth is not logical job backlog.
- Cost: periodic presence writes and stale-record management; avoids an additional central coordinator. Timing defaults, registry fields and health response contract are agreed below;
  cleanup, bounded probes and local lease tracking remain open.

## Heartbeat and lease timing

- Configurable defaults: 30s job lease, renewal every 10s, worker-presence heartbeat every 10s, presence stale after 30s, recovery scan every 5s.
- Renewal sets expiry to DB time plus lease duration. Presence is observational; recovery uses each job's lease.
- This balances renewal opportunities and pause tolerance against recovery delay and DB writes. Values are starting defaults, not benchmark-derived guarantees.
- Recovery detection precedes retry backoff and scheduling/delivery delays. Healthy jobs can keep renewing beyond 30s; the lease is not an execution timeout.

## Health and statistics

- GET /health/live checks API liveness without querying dependencies. GET /health reports timestamped summary/reasons, DB/broker availability, fresh worker counts by mode, current job counts by status, broker ready depth where supported, and outstanding outbox count.
- Return 503/unavailable for failed/unknown required dependency checks; otherwise 200/degraded for no fresh idle/busy workers or missing statistics; otherwise 200/healthy. All workers busy is normal.
- Ready depth counts available prompt copies across all priority queues, excluding
  reserved deliveries; duplicate/stale copies count. Outbox count counts outstanding
  intent records, not unique jobs. Unknown total depth (including partial query
  failure) is null with reason, never a partial sum presented as total. No extra
  transport in-flight/rate/latency metrics required initially. Reuse stats queries
  for dependency checks where sufficient; exact product probes remain open.
- Keep checks read-only and bounded. Unknown metrics are null with explanation. Observations are not a global atomic snapshot; current job counts are not historical attempt totals, and queue depth is not logical backlog.
- Separate liveness avoids confusing dependency/worker outages with API failure. Direct queries favor simplicity initially; caching, backlog thresholds, and rate/latency analytics are deferred.

## Background process placement

- Three application roles share a codebase/image: API, execution worker, and one maintenance process. Maintenance supervises independent async publisher, scheduler and expired-claim recovery loops; post-publication PENDING repair is deferred.
- Workers still pull/claim directly. Separate placement keeps HTTP and worker scaling/restarts independent of maintenance and avoids multiplying scans per worker.
- One maintenance instance initially; its failure pauses maintenance until restart resumes from durable state. Replication requires an explicit coordination design. Separate processes per loop are deferred until isolation/scaling needs justify them.
- Bounded dependency retries and observed unexpected task failure prevent silent loop loss. Additional maintenance visibility is explicitly deferred as a more-time improvement.


## Queue verification scope

- User delegates essential RabbitMQ delivery/configuration details to the future
  implementation/spec agent session, preserving agreed behavior. Details remain
  open; this is a handoff, not a new protocol agreement.
- Cover all six assignment-required test areas: submission/retrieval, completion,
  failure/retry, cancellation, idempotency and priority ordering. Integrate focused
  protocol checks where possible, adding only necessary distinct scenarios after
  selection; no fixed extra test count or standalone load-testing project.
- No numerical performance target is necessary; the brief specifies none. Finite
  harness deadlines detect hangs, not public SLAs. Verification will not establish
  production capacity, tail latency or HA. Test seams are open; no checks have run.
- RabbitMQ and starting topology selected; version/client/configuration remain open. Researched alternatives and compatibility
  questions are in [queue discussion](docs/design-questions/06-queue-technology.md#current-non-streaming-comparison-after-criteria-agreement);
  earlier recommendations are historical; latest explicit agreement governs.

## Database and API stack

- Selected PostgreSQL for relational persistence and FastAPI with Pydantic for the API, data modeling and input validation.
- These choices establish the implementation stack for the agreed relational authority/outbox and API boundaries; lifecycle and ownership checks remain transactional application/database responsibilities.
- Costs: a database service and schema management; accepted API contracts still require implementation. Use latest stable compatible releases, verified and pinned at setup. Use a PostgreSQL driver directly with SQL, without an ORM; particular driver, migration tooling and internal persistence interfaces remain open.
  Public models/validation and the four-table layout are agreed below.
- Direct user selections; no benchmark/comparative evaluation performed. See [stack discussion](docs/design-questions/07-database-and-api-stack.md).

- Encapsulate persistence behind a small module interface used by callers and behavioral tests. Preserve function signatures and observable transaction/ownership/result/error contracts when replacing mechanics; keep multi-write operations atomic internally. Direct SQL provides explicit control but requires us to manage SQL, mapping and transactions. No alternate adapter or exact test seam selected.

## Job identity

- jobs.id uses a UUID primary key generated before the submission transaction, supporting independent ID generation. Attempts/outbox and queue prompts reference this identity.
- Larger keys and less readable IDs are accepted versus integer identity. UUID variant remains open; identity establishes neither execution order nor submission idempotency. See [schema discussion](docs/design-questions/08-database-schema.md#s1-agreement-uuid-job-identity).

## Job type storage

- jobs.type is text with a CHECK allowing email, webhook, report and batch, plus matching Pydantic validation. This enforces the fixed assignment set for all writers without a separate enum/type table. Adding types requires migration and handler/validation updates.

## Job payload storage

- jobs.payload is non-null JSONB with job-type-specific Pydantic validation. Assignment page 4 explicitly requires JSON payload; JSONB is our PostgreSQL JSON storage choice. Type-specific input shapes are agreed in the API contract; additional DB shape constraints remain open. No per-type payload tables or JSON indexes selected.

## Job result storage

- jobs.result is nullable JSONB: SQL NULL until successful output exists, distinguishing absence from an empty object. Persist output atomically with completion and attempt finalization under ownership/lease checks; clear on manual retry. Partial batch checkpoints stay separate. Result shapes are agreed in the API contract; additional DB constraints remain open.

## Job status storage

- jobs.status is non-null text with CHECK for scheduled, pending, processing, completed, failed and cancelled, with matching application named values. No default: submission selects pending/scheduled explicitly. This enforces allowed values without a separate database enum; conditional transactional writes still enforce valid transitions and ownership.

## Job priority storage

- jobs.priority is INTEGER NOT NULL DEFAULT 1 with CHECK restricting values to 1–3 inclusive. This enforces the existing application priority contract; no broker mapping, index or priority policy change is implied.

## Per-job attempt budget

- Retain max_attempts on jobs to directly satisfy the assignment job model listing current/max attempts. Three attempts per cycle remains the baseline. Copy the global configured default (initially 3) into max_attempts at submission; existing jobs retain their budget when configuration changes. Claim/failure/recovery use the stored limit. attempts is INTEGER NOT NULL DEFAULT 0; max_attempts is INTEGER NOT NULL with no DB default. CHECK max_attempts > 0 and attempts BETWEEN 0 AND max_attempts. Manual retry preserves max_attempts; no client override selected.

## Retry-cycle storage

- jobs.retry_cycle is INTEGER NOT NULL DEFAULT 1 with CHECK >= 1. Increment once per accepted manual retry, unchanged by automatic retries. Cycle numbers distinguish attempt history and support existing expected-cycle conflict checks.

## Ownership column storage

- ownership_token is nullable UUID; lease_expires_at is nullable TIMESTAMPTZ; neither has a default. Both are present exactly during processing and cleared atomically on exit. Expired processing retains them until recovery; historical tokens remain in attempts. Conditional ownership/lease checks remain required.

## Four-table layout

- Approved jobs, job_attempts, outbox and workers layouts in the [schema topic](docs/design-questions/08-database-schema.md#s11-agreement-four-table-layout-and-attempt-constraints). Jobs uses nullable JSONB error, TIMESTAMPTZ lifecycle fields, nullable integer batch checkpoint and nullable unique text idempotency key.
- Attempt claim token doubles as primary key; UNIQUE(job_id, retry_cycle, attempt_number). Nullable outcome has CHECK completed/failed/lease_expired; SQL NULL means unresolved. An attempt failure need not be terminal job failure.
- Outbox stores id/job_id/created_at/published_at; multiple intents per job, priority read from jobs. Worker registry stores process identity/start/last-seen/mode/current job; mode CHECK idle/busy/draining, presence remains observational.
- Public JSON contracts, lifetime key bindings and starting indexes are agreed.
  Idempotency concurrency, remaining cross-field constraints and
  retention/FK deletion remain open. The updated_at conflict is resolved: omit it
  from every shared Job response and retain the schema without that column. See
  [API resolution](docs/design-questions/09-api-contract.md#review-follow-up-updated_at-conflicts-with-the-accepted-schema).

## Submission idempotency

- Same supplied key with matching submission returns the existing job; same key with different payload returns HTTP 409 Conflict and an explanatory error. Neither creates duplicate work or changes the existing job. Retain keys for at least 24 hours.
- User explicitly reaffirmed duplicate-versus-client-bug distinction. The brief requires existing-job returns for repeated keys without defining mismatched submissions; our chosen interpretation detects misuse rather than silently returning unrelated work.
- Full original type/payload/defaulted priority/requested schedule comparison, normalization, validation-before-lookup and lifetime key bindings are agreed in the API contract. Original schedule uses accepted immutable nullable requested_scheduled_at TIMESTAMPTZ alongside existing immutable type/payload/priority. Concurrency remains open; no fingerprint column selected. Manual-retry 409 remains separate.

## Starting indexes

- Reuse PK/UNIQUE indexes. Add jobs(status), jobs(type), jobs(available_at,id) WHERE scheduled, jobs(lease_expires_at,id) WHERE processing, outbox(created_at,id) WHERE unpublished, and non-unique outbox(job_id) WHERE unpublished.
- No additional attempt-history or worker indexes initially. Partial indexes target active maintenance work; heartbeat index updates are an accepted cost. Publisher still sorts joined priority before batch selection. Listing-order indexes await query needs; deferred PENDING repair needs no index now; no runtime query plans verified.

## Public API contract

- Accepted all six operations and schemas in [API contract](docs/design-questions/09-api-contract.md), plus existing liveness route. 201/Location for durable creation, 200 existing matching submission; shared Job response for retrieval and commands.
- Explicit POST cancel/retry commands constrain lifecycle changes. Conditional cancel permits pending/scheduled and repeats successfully for cancelled work; retry requires expected_retry_cycle and does not replay prior success.
- Type-specific mock payload/results, nonempty batch, nullable non-batch progress and structured safe errors. List uses optional status/type AND filters, limit/offset and created_at/id descending; full Job rows and no total count. Accept shifting pages under concurrent changes in exchange for simplicity.
- Idempotency compares normalized original inputs including type/priority/schedule, retains bindings for job lifetime with no cleanup/reuse initially. Preserve original inputs through existing immutable fields plus requested_scheduled_at; no duplicated payload snapshot.
- Preserve agreed health policy and uncertain-commit same-key guidance. Still open: numeric input limits, SQL concurrency/clock/query details and bounded probes. Design acceptance does not authorize application implementation.

## Input validation scope

- Delegate email/webhook syntax and length validation to Pydantic EmailStr/HttpUrl,
  using native messages/locations in our agreed 422 envelope; HttpUrl has a standard
  2083-character maximum. No custom regexes or outbound validity checks for mocks.
- Batch payload.items contains 1–10 opaque JSON values; validate only array/count,
  with no item content/schema checks. Supersedes prior object-only item restriction.
  Stable position/checkpoint semantics stand. Keeps mock scope small; real batch
  handlers would require their own item contracts. General request-size limits remain
  distinct and unselected. No application implementation authorized.

## Original submission schedule

- Add jobs.requested_scheduled_at nullable TIMESTAMPTZ, immutable after submission.
  NULL if schedule omitted/null; store explicit timestamps including past ones for
  immediately eligible jobs. Mutable available_at continues to serve scheduling/retry.
- Reuse immutable type/payload/priority for comparison; avoids duplicated JSON snapshots,
  canonical hashes or extra tables/indexes. Editing those inputs later would require
  revisiting preservation. Storage accepted; atomic concurrency protocol still proposed.

## Environment tooling (spec 00)

Selected under the setup implementation request: Python 3.15.2, PostgreSQL 19.0,
RabbitMQ 4.4.1, uv lock/install, Psycopg 3.3.9 binary/pool, aio-pika 10.2.3,
FastAPI 0.165.1 / Pydantic 2.14.4, Uvicorn 0.55.0, Yoyo 9.0.0 SQL migrations,
pytest 9.2.0 and Ruff 0.17.6. See [compatibility and alternatives](docs/specs/00-tooling.md).
Quorum priority maps 1–3 identically; persistent mandatory confirmed publishing,
no TTL/length limit, reject-publish overflow, and disabled broker delivery limit
preserve current transport contracts. Returned-message exception stands. These
setup choices do not settle application claim, reconnect, shutdown or test seams.


## Spec 01 implementation (2026-12-03)

- User accepted all spec 01 recommendations and real HTTP/persistence/transport
  seams, acknowledging temporary limitations between milestones. Only immediate
  mock email, retrieval and dependency-free liveness ship here; unsupported types
  and new future schedules return explicit 422 codes. No later-route placeholders.
- Yoyo applies the four-table schema and six agreed indexes before role startup.
  UUID4 identities and restrictive FKs retain job/worker/history; ownership,
  terminal/result and attempt-outcome pairs are checked. No cleanup/cascades.
- Explicit READ COMMITTED, unique-key INSERT arbitration and a separate fresh
  SELECT/JSONB comparison preserve concurrent idempotency without an upsert or
  fingerprint. Immutable requested schedule preserves input after eligibility changes.
- Job-row locks serialize claim, renewal, completion and uncertain-write verification;
  DB wall-clock sampling follows lock acquisition. This rejects stale owners even
  after lock waits. Job/attempt outcome commits together. Reconciliation waits for
  the original mutation, recognizing tokens/results without replaying an action.
- One publisher selects 20 ordered intents, performs bounded broker I/O outside SQL
  locks, and marks only after persistent mandatory positive confirmation. Ambiguity
  permits duplication. Parallel publishers need future coordination.
- Non-robust idle-only basic.get avoids a local waiting buffer and stale delivery-tag
  replay. Ack failure is ambiguous in the selected client; bounded close restores
  unresolved-delivery recovery, while an already valid owner may continue.
- Lease/heartbeat defaults 30s/10s, local safety margin 1s, DB/broker operation 5s,
  SQL lock/statement 3s, reconnect 1s, outage wait 10s, worker drain 15s. Driver
  cancellation cleanup is separately bounded; an independent lease watchdog stops
  local work during cleanup. Local monotonic ownership budget starts before granting calls and never outlives DB
  TTL. On ownership loss local work stops; expired recovery is deferred to spec 04.
- General body/string ceilings remain an accepted interim gap. Invalid Unicode,
  NUL and nonfinite JSON values return validation errors before storage.
- Prefer real-service behavior checks to internal mocks. Uncertain COMMIT tests use
  a wire proxy plus a deferred DB trigger barrier; simple exception injection would
  miss an original transaction still committing. There is no HA/performance claim.

## Spec 02 implementation (2026-12-03)

- User requested implementation and explicitly approved D1–D6 and real HTTP/Store/
  wire-fault verification with test-only startup outcome injection.
- Future email/webhook rows commit without intent; a configurable 1s scheduler locks
  up to 20 due candidates ordered available_at/id with SKIP LOCKED, rechecks DB wall
  time after locks and commits pending plus fresh intent. No schema changes. Bounded
  batches accept delayed eligibility under backlog; no latency SLA or priority change.
- Scheduler/publisher are independent supervised maintenance tasks. Broker reconnect
  cannot stall DB promotion; unexpected task exit is visible, dependency errors retry.
- Typed webhook simulated failure is distinct from cancellation/infrastructure/faults.
  Default action remains 1–2s with independent 80/20 random outcome and no outbound
  HTTP. Production has no deterministic outcome API/payload/env switches.
- Failure atomically finalizes current unexpired owner attempt and job. Stored budget
  counts committed claims; default three claims mean 30s then 60s backoff. Positive
  finite base is configurable, multiplier fixed 2, no jitter. Existing jobs keep budget
  but use current delay configuration; unrepresentable deadlines fail without partial writes.
- Ambiguous finalization retains the local action outcome. Fresh reconciliation locks
  job before history; recorded history proves failure after later state advancement.
  No additional write until unresolved history and valid ownership are confirmed.
- Manual retry locks FAILED plus expected cycle and atomically resets/increments/creates
  intent. Preserves identity/original input/key/budget/history; resets checkpoint too.
  Ambiguous commit returns 503 with GET/same-cycle guidance. Accept lack of command
  response replay rather than adding receipt storage or authorizing another cycle.
- Crash/expired-lease recovery and full outage coverage remain spec 04; later types,
  list/cancel/priority demonstration and diagnostic health remain later milestones.

## Spec 03 — inspection, cancellation and priority evidence

D1–D5 and additional HTTP/Store/wire-fault/Broker/process controls were explicitly
accepted on 2026-12-03. These supersede earlier planning-only scope statements.

- List full Job rows with optional AND filters, created_at DESC/id DESC and one
  parameterized limit+1 query. Reject duplicate/unknown query keys and malformed
  decimal pagination. Offset pages can shift as data changes; no total or snapshot.
- Retain current indexes. A reproducible 2,000-row EXPLAIN probe observes scan/filter
  index choices and top-N sorting; no latency target or extra index is implied.
- Cancel only pending/scheduled under the shared job-row lock; sample DB wall time
  after acquiring it. Set status/finished_at, clear ownership and preserve all other
  summary/history/checkpoint fields. Already cancelled is a read-only success.
- DB-only cancellation does not purge outbox/broker copies. Authoritative cancelled
  classification makes prepublished and late prompts harmless. Commit uncertainty
  returns cancellation-specific 503 guidance: GET; resending cancel is safe.
- Keep execution non-preemptive. Outbox full-candidate priority and fresh broker
  selection are distinct guarantees. Causal one-worker gates verify A/C/B without
  adding production controls or claiming global concurrent completion ordering.
- Offset cost, unbounded payload bytes, native returned-message priority exceptions,
  finite fault coverage and absent expired-lease recovery remain explicit limits.

## Spec 04 — safe failure recovery (2026-12-03)

The user’s direct implementation request authorizes D1–D6 and the specified real
HTTP/Store/wire/Broker/process controls, superseding the earlier draft-only handoff.

- Scan up to 20 expired claims ordered by expiry/id every configurable 5s. Each
  scanned token is a hint; recover each in its own job-locked transaction with a
  post-lock DB clock sample. Recheck status, token and expiry; stale scans cannot
  recover a renewed/replaced owner. Separate transactions limit lock duration at
  the cost of extra round trips and possible revisits under load.
- Share only failure outcome persistence/backoff with owner failure; retain separate
  ownership predicates. Atomically finalize the exact unresolved job/cycle/attempt
  as lease_expired and clear ownership. Preserve charged attempts, original input,
  checkpoint, stored budget and started_at. Missing history rolls back and fails
  maintenance visibly. Recovery creates no intent; only the due scheduler does.
- Maintenance startup requires PostgreSQL/migrations, without a RabbitMQ readiness
  dependency. Publisher, scheduler and recovery run as independent supervised tasks. Expected
  dependency errors retry; unexpected task failures cancel siblings and fail the
  role. Keep one maintenance replica; no progress-health or HA claim.
- An uncertain renewal clears local readiness and retains its last confirmed lease
  deadline. Reconcile under a fresh job lock with the original token before resuming;
  a connectivity probe cannot authorize work. The outage bound begins at the first
  observed failure, never resets on unsuccessful probes, and is capped by the
  confirmed local lease. Idle reconnection remains unbounded in duration.
- Monotonic budgets begin before ownership-granting calls; lock/response/commit
  delay consumes the budget. Startup now requires heartbeat + DB timeout to leave
  the lease safety margin. Shortened tests shorten associated timeouts too.
- Await failed heartbeat tasks so unexpected exceptions remain visible. Independent
  local supervision cancels abandoned actions and finalization. Signal drain resolves
  already-started claims and permits active conditional completion with renewals;
  bound expiry leaves the charged unresolved claim for recovery. Recheck stop after
  the DB probe before initiating receive.
- No schema/dependency/public endpoint changes. Recovery cannot undo external side
  effects or prove execution stopped at expiry. Retain duplicate-effect, native
  returned-message priority, single-maintenance and deferred PENDING-repair limits.

## Spec 05 — report execution and durable batch prefixes (2026-12-03)

Direct implementation was requested; proposed real-service seams and bounded item
gates were explicitly approved. Reuse common submission and existing schema; initialize
only batches at zero in the atomic INSERT. Reports simulate a uniform 3–5s action
and return a mock URL; no generated file or provider effect.

Store only one sequential completed prefix, with a 0.2s mock action per item. A
job-first lock and post-lock DB time authorize expected N→N+1 under the current
unexpired token, or confirm the same owner's duplicate N+1. Absolute count writes
would permit skipped work. Fresh locked reconciliation after uncertain COMMIT permits
only checkpoint retry at N or confirmation at N+1; keep the returned action and never
replay it in that attempt. Ownership change/expiry stops progression, inconsistent
prefixes fail visibly. Existing heartbeat/readiness/watchdog bounds remain active.

Keep final checkpoint separate from completion. Completion rejects incomplete batches
and derives the summary from immutable payload length. The extra commit preserves
observable 100% before finalization and the agreed recovery case. Every replacement
claim costs an attempt; exhaustion remains FAILED at 100%. Manual retry resets to
zero; waiting cancellation preserves progress. Add no historical prefix snapshots,
item rows or attempt endpoint, accepting limited past-item attribution. Checkpoints
support resumption, not exactly-once effects. Spec 06 and deferred features stay out
of scope. See spec 05 for fresh evidence and finite coverage limitations.

## Spec 06 — diagnostic operations and delivery (2026-12-03)

The user approved D1–D6 and expanded real-service tests/controls. One serialized,
supervised presence writer per process reports idle/busy/draining independently of
ownership. Safe repeated UPSERT preserves started_at; strict DB freshness filters
retained rows (defaults report 10s/stale 30s). Keep availability-before-receive and
lease reconciliation separate. Failed reports never charge attempts or confer
ownership; unexpected writer failure fails the role. A private presence socket is
closed before query cancellation, preventing the driver's cancel handshake from
extending drain. Idle exit allows a 0.2s final-report window within the existing
budget. Retain all rows/history; accept unbounded growth without retention policy.

Follow the exact Health model's fresh mode counts, resolving the older worker-total
prose discrepancy. Health is diagnostic; required dependency down/unknown is 503,
otherwise missing counts/no idle+busy capacity is 200 degraded, otherwise healthy.
Busy-only is healthy; failed jobs/backlog do not independently degrade it. Queue is
ready transport copies (duplicates included, reservations excluded), jobs are logical
rows and outbox is unpublished intents. Unknown counts are null with reasons.

One five-second collection is shared per API process with no historical cache.
A transient probe subprocess, rather than in-process cancellation, isolates pinned
Psycopg's potentially ten-second cleanup. Independently completed read-only/passive
sections are retained. Deadline kills/reaps the child and sockets; reaping keeps the
slot occupied, while new callers receive unknown promptly. This trades interpreter
startup/transient connections for bounded HTTP independent of driver cancellation.
SQL/lock limits are 1s, DB connect 2s; broker envelope 2s, passive query/close 1s each
under the parent budget. No dependency, schema, queue mutation or service is added.
Compose uses liveness alone; degraded diagnostics must not restart the API.

All application roles share explicit JSON context fields. Exception diagnostics keep
type/stack locations without message/source/locals that could expose inputs or
credentials. Server/client/service output remains separately documented. The complete
owned harness reuses prior regressions and adds health/modes/staleness/restart/log
checks with cleanup on success/failure. No CI provider, maintenance-progress proof,
HA, performance guarantee, retention, DLQ, aging or PENDING repair is added.

Presence ordering also covers uncertain server completion: confirm a DB wall-time
sample before sending the UPSERT, then update only if that sample is newer than
the stored last_seen_at. Closing a socket alone does not prove server rollback.
This prevents a delayed busy report from replacing a newer idle/draining report
without a new column or migration. The extra read costs one round trip. As with
leases/freshness, this assumes a reasonably synchronized DB wall clock; clock
correction is not a separate operational feature in this assignment.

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

See [job-log discussion](docs/design-questions/11-job-logs.md).


## Deterministic multiple-worker proof — 2026-12-04

Keep independent one-action workers and existing architecture. A real-process
HTTP/Store/RabbitMQ test holds two different jobs at action gates simultaneously,
verifies distinct worker ownership, leaves a third prompt broker-selectable and
then proves exactly one completed attempt per job. Either arrival order is valid;
no speed ratio or global completion ordering is promised. No production test
controls or autoscaling policy is introduced by this proof.


## Runtime timeouts — agreed 2026-12-04

Use configurable positive finite 60s per-attempt execution allowance, independent
of renewable leases. Actions/checkpoints/outage pauses count; queue waits, retry
backoff and final saving/reconciliation do not. Keep finalization on existing
lease/outage bounds so uncertain successful completion cannot become a timeout.
Record `execution_timeout` via normal failure/backoff/exhaustion without refunding
attempts; automatic batch retry resumes durable progress. DB token/lease authority
and shorter shutdown/ownership bounds win. This favors a small async implementation
over subprocess isolation or a whole-job lifetime deadline, accepting cooperative
cancellation and possible external-effect repetition. Implemented and verified:
140-test full isolated gate, Compose timeout/retry, restart and independent cleanup
passed; targeted fault/authority checks passed too. No DLQ/autoscaler implementation.


## Poison-message scope — agreed 2026-12-04

Quarantine malformed job-ID prompts and PostgreSQL-confirmed missing jobs only.
Keep ordinary action failures/timeouts/exhaustion in DB retry/history; dependency
errors never prove poison. Confirmed persistent mandatory republish to separate
durable quorum `<work-queue>.dlq` precedes original ack; uncertain publication keeps
the original recoverable, post-confirm crash permits duplicate quarantine. Keeping
work-queue arguments unchanged supports retained queues. Retain original bytes and
allowlisted reason/source/time/worker/priority, without arbitrary headers/raw-body
logs. Bound quarantine at 1,000 ready messages or 10 MiB bodies with reject-publish,
no TTL/eviction (quorum may overshoot slightly); full/oversized handoff backpressures
rather than discarding the original. Provide bounded CLI metadata inspection with
raw-byte opt-in and explicit discard-next-N, no redrive/API/UI. Inspection may
reorder; discard targets current next entries, not a saved snapshot. Verification
scope and bounded transport handoff gate are accepted. User subsequently deferred
implementation to a new session; current output is [the agreed specification](docs/gap-tasks/dlq.md)
only, with no DLQ runtime/tests/topology added. No persistent JobLog storage is introduced.

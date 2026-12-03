# Assignment Plan

## Resume here

- **Phase:** design discussion and learning; implementation and test seams are not authorized/confirmed yet.
- **Current topic:** [S12 original-input persistence and atomic idempotency](design-questions/08-database-schema.md#s12-proposal-preserve-only-the-missing-immutable-input); API contracts remain agreed.
- **Latest agreement (stack):** PostgreSQL; FastAPI/Pydantic; latest stable compatible releases verified/pinned at setup. Direct database driver with SQL, no ORM; persistence module hides mechanics behind stable signatures and behavioral contracts shared by callers/tests. Particular driver/migrations/contracts remain open. No implementation authorized.
- **Current conclusion:** RabbitMQ selected with explicit native returned-message priority exception, superseding unconditional P4. D1–D5, O1, P1–P5 (P4 revised) and PF1 recorded; starting topology also agreed; version/client/configuration/protocol still open.
- **Last agreement:** recovery is the sole authority for lease-expiry transitions. Consumers acknowledge confirmed PROCESSING deliveries regardless of expiry; no opportunistic recovery, direct takeover, execution, or extra attempt. Recovery independently schedules backoff or marks FAILED. This does not mandate a separate deployment.
- **Last agreement (baseline DB outage):** pause new receives, keep unresolved deliveries unacknowledged/recoverable, and retry DB access at a configurable fixed interval with bounded timeouts. API returns friendly 503 when submission persistence cannot be confirmed; never intentionally accept unpersisted work. An uncertain commit may have saved the job, so retry submissions with the same idempotency key. See [decision](design-questions/01-job-source-of-truth.md#follow-up-database-unavailable-during-claim-or-classification).
- **Prior running-attempt agreement:** pause cooperatively; wait only until the earlier of configured outage-wait limit or loss of safely established lease validity; confirm ownership before resume. Settings names/values and local lease tracking remain open.
- **Last agreement (Q4 behavior):** retrying the normal conditional claim is safe. Retain the original pre-generated token to recognize an already committed own PROCESSING claim with unexpired lease, without another attempt charge. PENDING permits a fresh atomic claim with a fresh token; never force-reclaim PROCESSING. Confirmed ownership uses normal acknowledgement/execution; unresolved DB errors mean neither. Other confirmed states use existing rules. See [agreement](design-questions/02-worker-crash-recovery.md#clarification-why-not-simply-claim-again).
- **Last agreement (ack failure):** user proposed retrying acknowledgement once when straightforward/safely supported; otherwise execution proceeds under confirmed valid DB ownership. Ack calls must be bounded by lease validity; log failures, no extra attempt charge. Clarification: late redelivery can also validly claim a later PENDING attempt. See [decision](design-questions/01-job-source-of-truth.md#follow-up-acknowledgement-fails-after-a-confirmed-claim).
- **Latest Q3 explanation:** a lost queue copy is not retrieved; the durable PENDING job still contains the data and its ID can be republished through fresh outbox intent. Published means historical queue acceptance, not proof of current delivery presence. See [discussion](design-questions/01-job-source-of-truth.md#discussion-where-does-a-lost-published-message-come-from-again).
- **Last agreement (Q3):** add periodic reconciliation of long-waiting PENDING jobs through fresh outbox intent, leaving status/attempt count unchanged. Start with independently configurable fixed stale-age threshold and scan interval plus a republication cooldown. Adaptive timing from observed waits is deferred; no numeric values selected. See [agreement/reasoning](design-questions/01-job-source-of-truth.md#direction-adaptive-timing-for-pending-reconciliation).
- **Last agreement (workers):** independent pull workers, one active job per process, local supervision, no central assignment manager; separate relational worker-presence registry alongside authoritative job leases. Statistics come from jobs/attempts, worker registry, and broker, with transport depth distinct from logical backlog.
- **Last agreement (execution):** all-async supervisor, heartbeat tasks, and handlers; one active job per worker process. Yielding I/O keeps heartbeats responsive; blocking integrations may later use targeted offload. Dedicated threads/processes are not selected initially.
- **Last agreement (timing):** configurable 30s job lease, renewal every 10s, worker presence every 10s, presence stale at age >= 30s, recovery scan every 5s. Renewal sets expiry to DB time plus lease duration. Defaults are not performance guarantees.
- **Last agreement (health):** GET /health/live is dependency-free API liveness. GET /health reports summary/reasons, dependencies, fresh workers by mode, current job counts, broker ready depth where supported, and outstanding outbox count. 503 for failed/unknown required dependencies; otherwise 200 degraded for absent fresh idle/busy workers or missing statistics, else healthy. Read-only bounded checks, explicit unknowns, no global atomic snapshot.
- **Last agreement (placement):** three application roles share codebase/image: API, execution worker, one maintenance process. Maintenance runs supervised independent async publisher/scheduler/recovery loops; reconciliation belongs there once designed. No central assignment manager or maintenance HA initially. Expected failures retry; unexpected loop loss must be visible/restarted.
- **Last agreement (scope):** defer additional maintenance availability/progress monitoring as a more-time improvement; it is not required by the brief. Existing health/registry and maintenance supervision agreements stand.
- **Last agreement (priority):** non-preemptive pickup: claimed/running work continues. User specified descending-priority outbox publication without faster polling; numeric cadence and ties remain open.
- **Last agreement (priority scope):** normal publication delay accepted. Apply priority to outstanding outbox selection and available queue prompts independently; lower-priority queued work may be claimed before a higher-priority job is published. No global ordering over all DB PENDING work. Priority-aware dequeue required; concrete mechanism/prefetch unresolved.
- **Last agreement (fairness):** defer priority aging; initial strict base-priority ordering accepts possible low-priority starvation. Keep the trade-off in design/interview notes and [deferred feature](nice-to-have/priority-aging.md).
- **Last agreement (retry priority):** automatic/manual retries retain original priority with no boost. Backoff controls eligibility independently. Configurable policy/UI remains future work.
- **Last agreement (durability D1):** prefer local restart persistence with retained storage, but allow an ephemeral queue if the best-fitting technology lacks persistence; reconstruct lost prompts through DB/outbox/PENDING reconciliation, accepting repair delay/duplicates. No broker HA or host-failure zero-loss requirement. See [agreement](design-questions/06-queue-technology.md#d1-agreement-preferred-restart-persistence-with-ephemeral-fallback).
- **Last agreement (D2):** confirm acceptance into intended transport queue/storage under selected configuration before marking outbox published; local send alone is insufficient. No universal per-message fsync/replication requirement. Failure/uncertainty retains intent for retry; later loss uses reconciliation. Product/client mechanics remain open. See [agreement](design-questions/06-queue-technology.md#d2-agreement-publication-acceptance).
- **Last agreement (D3):** no intentional time-based waiting-prompt expiry or idle-queue expiry/deletion initially, except empty unreferenced definitions may disappear/recreate without loss of waiting prompts (later explicit agreement); retire individual prompts through agreed disposition rules. No infinite-storage promise; mandatory product retention limits require explicit review. See [agreement](design-questions/06-queue-technology.md#d3-agreement-retention-and-expiry).
- **Last agreement (D4):** no intentional overflow drop/eviction; prefer rejection/backpressure with bounded publication waits, retaining outstanding outbox intent on failure/uncertainty. No numerical capacity limit/new API admission policy. Backlog may grow; no unlimited-storage/progress guarantee. See [agreement](design-questions/06-queue-technology.md#d4-agreement-capacity-and-drop-behavior).
- **Last agreement (D5):** unresolved deliveries stay unacknowledged; prefer transport-managed restoration after a configurable period, with earlier restoration on detected disconnect allowed. Redelivery uses normal DB claim/classification, not PROCESSING takeover. Mechanism/settings remain for selection; no priority exception. See [agreement](design-questions/06-queue-technology.md#d5-agreement-unresolved-delivery-recovery).
- **Last agreement (O1):** existing health fields suffice; ready depth counts selectable prompt copies across all priorities excluding reservations, with duplicates counted. Unknown/partial total is null with reason; outbox counts intent rows and DB statuses count jobs. No additional transport metrics initially; reuse stats queries as dependency checks where sufficient. See [agreement](design-questions/06-queue-technology.md#o1-agreement-minimum-queue-statistics-in-health).
- **Last agreement (P1):** user chose integer application priorities 1–3, default 1 (lowest), replacing proposed 0–2. Preserve distinct urgency levels through later mapping. See [agreement](design-questions/05-priority.md#p1-agreement-application-priority-values).
- **Last agreement (P2):** built-in equal-priority FIFO where provided, without custom restoration or guaranteed tie order across retries/duplicates/redelivery/concurrent claims; no guaranteed original-age position for retry. Outbox tie-break was separate; now agreed under P5 below. See [agreement](design-questions/05-priority.md#p2-agreement-after-clarification).
- **Last agreement (P3):** one receive/resolution only when idle and ready to claim/execute, no local waiting buffer or receives while busy/DB-paused/draining. Selection occurs at transport reservation, not later DB commit; later arrivals do not displace selected work, concurrent commit/start/completion order may differ. See [agreement](design-questions/05-priority.md#p3-agreement-capacity-aware-receiving-and-reservations).
- **Last agreement (P4 revised):** RabbitMQ native returned-message priority exception accepted; ordinary fresh-priority ordering stands, returned low priority may precede higher available work. No frequency/duration bound or application retry boost. Supersedes original P4. See [revision](design-questions/05-priority.md#p4-revision-accepted-rabbitmq-returned-message-exception).
- **Last agreement (P5):** outbox priority DESC, publication-intent creation time ASC, stable intent ID, before bounded batch selection. No original-job-age advantage or transport FIFO promise. See [agreement](design-questions/05-priority.md#p5-agreement-outbox-equal-priority-tie-break).
- **Last agreement (PF1):** six required assignment test areas are baseline; integrate focused queue-protocol checks where practical, add only necessary distinct scenarios after selection. No fixed extra count, numerical performance target or dedicated load project. Exact seams unapproved; no checks run.
- **Last agreement (selection):** RabbitMQ chosen with native returned-message priority exception; prior alternatives/recommendations historical. No normalization/custom selector to restore strict return priority. User expects sub-percent/1% returns under ordinary networking; recorded solely as unmeasured hypothesis, not assumed/guaranteed bound. See [agreement](design-questions/06-queue-technology.md#agreement-rabbitmq-with-returned-message-priority-exception).
- **Last agreement (empty-queue exception):** permit deletion/recreation of empty unreferenced queue definitions without expiry/loss of waiting prompts; independent of product choice.
- **Last agreement (T1 starting topology):** one local RabbitMQ node/service, one durable quorum work queue shared by all priorities/workers, retained data volume; no broker HA. Accepted as starting point, configuration tuning later. No extra queues/custom selector/normalization. See [agreement](design-questions/06-queue-technology.md#t1-agreement-minimal-rabbitmq-starting-topology).
- **Awaiting user input:** storage column accepted; unique-key INSERT DO NOTHING plus separate fresh-snapshot SELECT/compare in READ COMMITTED remains a separate proposal, not accepted.
- **Latest agreement:** email/webhook validation delegates to Pydantic EmailStr/HttpUrl and native error messages mapped into agreed 422 envelope. Batch items are 1–10 arbitrary JSON values, no item-content schema; supersedes object-only restriction. Complete API contract and prior lifecycle rules stand.
- **Latest agreement (S12 storage):** add immutable nullable requested_scheduled_at TIMESTAMPTZ, preserving original validated schedule; NULL if omitted/null, explicit past timestamps retained too. Reuse immutable type/payload/priority. No snapshot/hash or extra index.
- **Latest explanation (S12 concurrency):** standard PostgreSQL UNIQUE + INSERT ON CONFLICT DO NOTHING RETURNING, then separate SELECT/compare in READ COMMITTED; database arbitrates same-key races, no application/distributed lock. Matching=>200, differing=>409; initial outbox only on successful new immediate insert, transactionally. Protocol remains proposed.
- **Next planned discussion:** feedback on standard PostgreSQL concurrency flow; storage accepted separately. Other parked protocol/configuration and test-seam details remain open. No implementation authorized.
- **Deferred user idea:** only after everything in the assignment, if time remains: environment-default prioritization object, admin overrides, simulation and live-testing controls; captured in policy/UI backlog. No current runtime change or implementation authorization.
- **Frontend ideas:** central backlog in [docs/ui-ideas.md](ui-ideas.md); revisit when frontend planning begins and capture new ideas there. This does not authorize frontend implementation.
- **Learning notes:** maintain dedicated interview-worthy decision notes under ignored `interview-prep/`; first note covers async versus threads/processes. See AGENTS.md for the ongoing instruction.
- **Parked:** detailed PENDING reconciliation coordination proposal remains unagreed; cross-episode outstanding-intent handling stays open. User prioritized broader system coverage given the two-day budget.
- **Optional scope:** mandatory requirements first; [DLQ](nice-to-have/dlq.md) remains deferred.
- **After Q3 (provisional):** technology/priority choices as dependencies become clear. Retry schema/API/clock details remain parked in their relevant records.

Maintain this section after every design-discussion turn, including explanations
without agreement. It controls where to resume; [system-design.md](system-design.md)
controls the consolidated agreed behavior. Surface inconsistencies for resolution.

## Current scope and status

The user reports a two-day time budget. Scaffolding is complete. We are now discussing design questions one at a time;
implementation and exact test seams remain unconfirmed; high-level verification scope is agreed. Database authority, transactional
outbox, atomic claims, and lease/token-based worker recovery are agreed architecturally.
Source: `PY-Backend-Senior-job-queue-Kit-Assignment.pdf` (nine pages).

The required submission filenames are kept at the repository root, including
`DECISIONS.md`; use that file for consequential choices rather than a second decision log.

## Confirmed requirements

- Python 3.11+, a web framework, relational persistence, and queue/cache technology.
- Separate API and worker processes; Docker Compose runs both.
- Submit jobs; retrieve status/result/error; list with status/type filters;
  cancel pending/scheduled jobs; manually retry failed jobs; health with queue statistics.
- Job statuses: scheduled, pending, processing, completed, failed, cancelled.
- Persist identifiers, type, JSON payload/result, priority, attempts/max attempts,
  errors, progress, optional execution time, timestamps, and idempotency keys.
- Atomic pickup across workers: only one worker claims a job at a time.
- Automatic exponential-backoff retry with three attempts; terminal failure after exhaustion.
- Higher-priority jobs run before lower-priority eligible jobs.
- Brief: repeated keys return existing job; retain >=24h. Agreed distinction reaffirmed: matching submission returns existing job; same key/different payload returns 409 to expose client bugs. Brief does not explicitly define mismatched submissions.
- Mock email: sleep 1-3 seconds and return a message ID.
- Mock webhook: sleep 1-2 seconds, 80% success / 20% simulated failure.
- Mock report: sleep 3-5 seconds and return a file URL.
- Mock batch: process items with a small delay, track percentage, return a summary.
- At least six meaningful tests: submission/retrieval, completion, failure/retry,
  cancellation, idempotency, priority ordering. Test seams are not yet confirmed.
- README includes run/test instructions, an example submission, and architecture overview.
- DECISIONS covers claiming, crash recovery, priority, retry timing, and more-time trade-offs.
- AI_USAGE records actual tool usage, help, corrections, and limitations.

## Scope distinctions in the brief

The detailed requirements describe scheduling and crash recovery, while the technical
checklist labels these Should Have. Health with queue statistics is also an API
requirement and a Should Have. Batch progress is specified for the mock job but
also listed as Nice to Have. Resolve intended scope explicitly during planning.

Other Should Have items: structured JSON logging with job context, graceful shutdown
that finishes the current job before exit.

Other Nice to Have items: multiple concurrent workers, job timeouts, dead letter queue.
Job logs are optional but recommended.

Implement Nice to Have features only after mandatory requirements are complete and
if time allows. Track each encountered feature in a dedicated file under
`docs/nice-to-have/`, using short filenames. Current record:
[dead-letter queue for poison messages](nice-to-have/dlq.md). These records preserve
future work; they do not promote optional features into required scope.

## Open questions for the next discussion

Track discovered cross-topic questions in the [open design questions register](open-design-questions.md).

- PostgreSQL, FastAPI with Pydantic, and RabbitMQ selected; versions, database access/migration tooling, queue protocol and dependency tooling remain open.
- Source of truth and coordination between database state and queue delivery.
- Claim ownership, recovery, and treatment of stale workers and repeated execution.
- Retry timing, attempt counting, and manual-retry semantics.
- Scheduling, cancellation races, priority ties, and idempotency-key conflicts.
- Scope of Should Have / Nice to Have features within the time budget.
- Public behavioral test seams, real dependencies, and deterministic failure/time controls.

## Suggested delivery order (not yet agreed)

1. Submit, persist, enqueue, process, and retrieve a completed job.
2. Failure, backoff, attempt exhaustion, and manual retry.
3. Priority, cancellation, and submission idempotency.
4. Agreed scheduling and recovery behavior, including concurrency checks.
5. Clean container startup, required tests, documentation, and explanation rehearsal.

## Current design reference

[Current system design](system-design.md) consolidates agreed responsibilities,
data concepts, lifecycle transitions, atomic operations, invariants, and unresolved
contracts. Update it after each agreed answer and check for conflicting rules.
Question documents retain the reasoning; DECISIONS.md retains the submission summary.

## Design discussion record

Each main question has a document in `docs/design-questions/`, with follow-ups as
subheadings on the same page. Recommendations remain separate from agreed decisions.
Summarize accepted submission-relevant choices in the root `DECISIONS.md`.

1. [Job source of truth and queue responsibility](design-questions/01-job-source-of-truth.md) - architectural approach agreed; concrete protocols open.

2. [Worker crash recovery and ownership](design-questions/02-worker-crash-recovery.md) - leases, heartbeats, per-claim tokens, and conditional writes agreed; operational details open.

3. [Retry policy and attempt accounting](design-questions/03-retry-policy.md) - committed-claim accounting and pre-handler crash gap accepted; recovery rescheduling and shared scheduling path agreed; configurable 30s/60s delays without jitter agreed, jitter deferred; separate attempt history agreed; fresh manual-retry cycles preserving stored max_attempts agreed; expected-cycle preconditions and 409 conflicts agreed; manual-retry summary resets and current-cycle started_at agreed; automatic-retry error summaries and terminal timestamp semantics agreed; acknowledgements and remaining response/error-format details open.

4. [Batch processing and external-action assumptions](design-questions/04-batch-processing.md) - sequential items, batch-only progress, automatic checkpoint resumption, manual reset, and external-service idempotency assumption agreed.

5. [Priority ordering](design-questions/05-priority.md) - non-preemptive pickup and separate outbox/available-queue scope agreed; no aging or retry boost initially; ties and mechanism open.

6. [Queue technology comparison](design-questions/06-queue-technology.md) - RabbitMQ and starting topology selected with explicit returned-message priority exception; versions/client/configuration/protocol remain open.

7. [Database and API stack](design-questions/07-database-and-api-stack.md) - PostgreSQL and FastAPI with Pydantic explicitly selected; implementation details open.

8. [Database schema](design-questions/08-database-schema.md) - four-table discussion started; S1–S11 agreed; four-table layouts approved, explicit unresolved contracts remain.

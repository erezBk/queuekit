# Assignment Plan

## Resume here

- **Phase:** design discussion and learning; implementation and test seams are not authorized/confirmed yet.
- **Current topic:** user redirected to core worker architecture: coordination, heartbeat reporting, worker presence, and health/statistics. See [current discussion](design-questions/02-worker-crash-recovery.md#discussion-worker-coordination-presence-and-statistics).
- **Current conclusion:** user's proposed old-message handling is consistent with the job-ID prompt contract. An old delivery may atomically claim current PENDING work, including a newer retry cycle; current DB cycle/budget and a fresh token govern the attempt. No cycle/delivery-generation discriminator needed for lifecycle safety.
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
- **Awaiting user input:** PDF check found no explicit or necessary implied requirement for maintenance registration/progress reporting. Recommend deferring that additional visibility and moving to technology/priority choices; not yet agreed. Existing worker registry/health contract remains agreed.
- **Next discussion:** confirm whether to park optional maintenance visibility, then technology stack and priority mechanism. No maintenance reporting protocol proposed.
- **Learning notes:** maintain dedicated interview-worthy decision notes under ignored `interview-prep/`; first note covers async versus threads/processes. See AGENTS.md for the ongoing instruction.
- **Parked:** detailed PENDING reconciliation coordination proposal remains unagreed; cross-episode outstanding-intent handling stays open. User prioritized broader system coverage given the two-day budget.
- **Optional scope:** mandatory requirements first; [DLQ](nice-to-have/dlq.md) remains deferred.
- **After Q3 (provisional):** technology/priority choices as dependencies become clear. Retry schema/API/clock details remain parked in their relevant records.

Maintain this section after every design-discussion turn, including explanations
without agreement. It controls where to resume; [system-design.md](system-design.md)
controls the consolidated agreed behavior. Surface inconsistencies for resolution.

## Current scope and status

The user reports a two-day time budget. Scaffolding is complete. We are now discussing design questions one at a time;
implementation and test scope remain unconfirmed. Database authority, transactional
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
- Repeated idempotency keys return the existing job; retain keys for at least 24 hours.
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

- Framework, relational database, queue technology, and dependency tooling.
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

3. [Retry policy and attempt accounting](design-questions/03-retry-policy.md) - committed-claim accounting and pre-handler crash gap accepted; recovery rescheduling and shared scheduling path agreed; configurable 30s/60s delays without jitter agreed, jitter deferred; separate attempt history agreed; fresh three-attempt manual-retry cycles agreed; expected-cycle preconditions and 409 conflicts agreed; manual-retry summary resets and current-cycle started_at agreed; automatic-retry error summaries and terminal timestamp semantics agreed; acknowledgements and remaining response/error-format details open.

4. [Batch processing and external-action assumptions](design-questions/04-batch-processing.md) - sequential items, batch-only progress, automatic checkpoint resumption, manual reset, and external-service idempotency assumption agreed.

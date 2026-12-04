# Assignment Plan

## Resume here

- **Phase:** specs 00–06 implemented and verified; required delivery work is complete.
- **Latest work:** [Spec 06 evidence](specs/06-operate-and-submit-the-system.md#completion-evidence-and-limitations), final source `0de6aa1`: fresh complete gate exited 0, 126 tests in 300.74s, Ruff, query plans, all composed journeys, retained restart and independent cleanup.
- **Authorization:** user requested implementation and explicitly approved D1–D6 plus expanded real-service seams and test-only controls on 2026-12-03.
- **Awaiting input:** review the Test workload form and explanation in the updated mockup. User accepted a burst of server-generated normal jobs and requested explanatory UI copy; exact limits, failure/idempotency and endpoint contracts remain unagreed.
- **Latest client refinement:** user requested warm cancelled styling similar to failed and modal dialogs for New job and Inspect; updated mockup awaits review.
- **Next planned work:** after mockup feedback, discuss the burst size limit, then remaining generator semantics one question at a time. SSE/update semantics remain subsequent topics. No frontend stack or generator/SSE implementation is authorized by discussion; completed backend milestone remains unchanged.
- **Agreed baseline:** PostgreSQL, FastAPI/Pydantic, direct SQL/no ORM; four-table layout and API contracts; shared durable quorum queue and accepted native returned-priority exception. Spec 00 selects Psycopg, aio-pika, uv/Yoyo, exact pins and identity priority mapping 1–3; specs 01–02 settle claim/clock/transport/scheduler/retry protocols; specs 03–06 complete controls, recovery, handlers and operations. Only explicitly deferred scope remains.
- **Deferred scope:** optional DLQ, aging, post-publication PENDING repair, policy/admin controls and maintenance-progress monitoring; frontend ideas stay in [UI backlog](ui-ideas.md). Q3 remains deferred.

Maintain this section after every design-discussion turn, including explanations
without agreement. It controls where to resume; [system-design.md](system-design.md)
controls consolidated agreed behavior. Surface inconsistencies for resolution.

## Current scope and status

The original two-day budget is historical. Specs 00–06 have recorded real-service evidence. Spec 06 passed the complete fresh delivery gate; see its linked completion record. Database authority, transactional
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
  cancellation, idempotency, priority ordering. Real-service seams and controls are confirmed through spec 06; new or changed seams require confirmation.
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
[dead-letter queue for poison messages](nice-to-have/dlq.md) and
[post-publication PENDING delivery-loss repair](nice-to-have/pending-delivery-repair.md). These records preserve
future work; they do not promote optional features into required scope.

## Original planning questions (historical)

The following list predates the sequential implementation specs. Concrete DB,
transport, tooling, shutdown and diagnostic protocols are now resolved in specs
00–06 and the current system design. Remaining size/retention/provider and optional
operational gaps remain explicitly deferred; this list is not an unfinished agenda.

Track discovered cross-topic questions in the [open design questions register](open-design-questions.md).

- updated_at conflict resolved: omitted from Job responses; remaining review findings follow below.
- Concrete DB clock/locking, uncertain-write verification and atomic submission-idempotency concurrency protocols; accepted ownership/retry/cancellation rules stand.
- PENDING delivery-loss repair explicitly deferred to [backlog](nice-to-have/pending-delivery-repair.md); not a current-delivery requirement.
- Compatible version pins, driver/migrations/dependency tooling, RabbitMQ priority mapping, configuration and publish/receive/ack/recovery/probe mechanics.
- Graceful shutdown, bounded outage/lease tracking settings and remaining request-size limits.
- Remaining Should Have / Nice to Have scope clarification within the time budget; explicitly deferred features remain deferred.
- Public behavioral test seams, real dependencies, and deterministic failure/time controls.

## Original suggested delivery order (superseded by the agreed spec roadmap)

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

These summaries preserve the original discussion stage; later implementation
resolutions in the topic documents/system design/specs supersede their open mechanics.

Each main question has a document in `docs/design-questions/`, with follow-ups as
subheadings on the same page. Recommendations remain separate from agreed decisions.
Summarize accepted submission-relevant choices in the root `DECISIONS.md`.

1. [Job source of truth and queue responsibility](design-questions/01-job-source-of-truth.md) - architectural approach agreed; concrete protocols open.

2. [Worker crash recovery and ownership](design-questions/02-worker-crash-recovery.md) - leases, heartbeats, per-claim tokens, and conditional writes agreed; operational details open.

3. [Retry policy and attempt accounting](design-questions/03-retry-policy.md) - committed-claim accounting and pre-handler crash gap accepted; recovery rescheduling and shared scheduling path agreed; configurable 30s/60s delays without jitter agreed, jitter deferred; separate attempt history agreed; fresh manual-retry cycles preserving stored max_attempts agreed; expected-cycle preconditions and 409 conflicts agreed; manual-retry summary resets and current-cycle started_at agreed; automatic-retry error summaries and terminal timestamp semantics agreed; state-based acknowledgements and HTTP/error contracts agreed; concrete DB/transport mechanics open.

4. [Batch processing and external-action assumptions](design-questions/04-batch-processing.md) - sequential items, batch-only progress, automatic checkpoint resumption, manual reset, and external-service idempotency assumption agreed.

5. [Priority ordering](design-questions/05-priority.md) - non-preemptive pickup and separate outbox/available-queue scope agreed; no aging or retry boost initially; queue/outbox tie policies and returned-message exception agreed; transport mapping/receive mechanics open.

6. [Queue technology comparison](design-questions/06-queue-technology.md) - RabbitMQ and starting topology selected with explicit returned-message priority exception; versions/client/configuration/protocol remain open.

7. [Database and API stack](design-questions/07-database-and-api-stack.md) - PostgreSQL and FastAPI with Pydantic explicitly selected; implementation details open.

8. [Database schema](design-questions/08-database-schema.md) - S1–S11 layouts, S12 original-schedule storage and S13 indexes agreed; atomic S12 concurrency and explicitly recorded gaps remain open.

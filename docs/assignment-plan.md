# Assignment Plan

## Resume here

- **Phase:** design handoff preparation; user prioritizes moving to specs and implementation ASAP. This turn changes scope/documentation only; no specs or application code generated.
- **Latest completed work:** final coherence review of system-design.md against the API/schema/ownership contracts and decision summary. No material contradiction found in the agreed core behavior. Important open handoff items: concrete DB concurrency/time and uncertain-write handling, RabbitMQ delivery/configuration, and worker shutdown/abandonment behavior. No specs or implementation created.
- **Current input:** [system design](system-design.md), [API contract](design-questions/09-api-contract.md), and [open contracts](open-design-questions.md). Q3 remains explicitly deferred, not a blocker.
- **Latest agreement / awaiting input:** review findings presented; no new design agreement or reconciliation proposal. Initial delivery still has no automatic repair for a lost prompt after confirmed publication; its job can remain PENDING indefinitely. The earlier S12 concurrency flow remains unaccepted separately.
- **Next planned work:** prepare handoff into spec creation/implementation, following user direction; do not reopen deferred Q3. Essential RabbitMQ delivery/configuration is delegated to that future session. DB time/uncertain-write mechanics, graceful shutdown and other recorded implementation details still need concrete treatment; do not silently label those resolved.
- **Agreed baseline:** PostgreSQL, FastAPI/Pydantic, direct SQL/no ORM; four-table layout, requested_scheduled_at and starting indexes; public API/validation; RabbitMQ with durable shared quorum queue and accepted native returned-priority exception. Versions/client/configuration and exact test seams remain open. See [current register](open-design-questions.md) for the remaining contracts.
- **Deferred scope:** optional DLQ, aging, post-publication PENDING repair (including adaptive timing), policy/admin controls and maintenance-progress monitoring remain deferred; frontend ideas stay in [UI backlog](ui-ideas.md). Keep interview-worthy learning notes in ignored interview-prep/ as required by AGENTS.md.

Maintain this section after every design-discussion turn, including explanations
without agreement. It controls where to resume; [system-design.md](system-design.md)
controls consolidated agreed behavior. Surface inconsistencies for resolution.

## Current scope and status

The user reports a two-day time budget. Scaffolding is complete. Core design agreements are recorded; coherence review and
remaining contracts are being addressed one at a time;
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
[dead-letter queue for poison messages](nice-to-have/dlq.md) and
[post-publication PENDING delivery-loss repair](nice-to-have/pending-delivery-repair.md). These records preserve
future work; they do not promote optional features into required scope.

## Open questions for the next discussion

Track discovered cross-topic questions in the [open design questions register](open-design-questions.md).

- updated_at conflict resolved: omitted from Job responses; remaining review findings follow below.
- Concrete DB clock/locking, uncertain-write verification and atomic submission-idempotency concurrency protocols; accepted ownership/retry/cancellation rules stand.
- PENDING delivery-loss repair explicitly deferred to [backlog](nice-to-have/pending-delivery-repair.md); not a current-delivery requirement.
- Compatible version pins, driver/migrations/dependency tooling, RabbitMQ priority mapping, configuration and publish/receive/ack/recovery/probe mechanics.
- Graceful shutdown, bounded outage/lease tracking settings and remaining request-size limits.
- Remaining Should Have / Nice to Have scope clarification within the time budget; explicitly deferred features remain deferred.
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

3. [Retry policy and attempt accounting](design-questions/03-retry-policy.md) - committed-claim accounting and pre-handler crash gap accepted; recovery rescheduling and shared scheduling path agreed; configurable 30s/60s delays without jitter agreed, jitter deferred; separate attempt history agreed; fresh manual-retry cycles preserving stored max_attempts agreed; expected-cycle preconditions and 409 conflicts agreed; manual-retry summary resets and current-cycle started_at agreed; automatic-retry error summaries and terminal timestamp semantics agreed; state-based acknowledgements and HTTP/error contracts agreed; concrete DB/transport mechanics open.

4. [Batch processing and external-action assumptions](design-questions/04-batch-processing.md) - sequential items, batch-only progress, automatic checkpoint resumption, manual reset, and external-service idempotency assumption agreed.

5. [Priority ordering](design-questions/05-priority.md) - non-preemptive pickup and separate outbox/available-queue scope agreed; no aging or retry boost initially; queue/outbox tie policies and returned-message exception agreed; transport mapping/receive mechanics open.

6. [Queue technology comparison](design-questions/06-queue-technology.md) - RabbitMQ and starting topology selected with explicit returned-message priority exception; versions/client/configuration/protocol remain open.

7. [Database and API stack](design-questions/07-database-and-api-stack.md) - PostgreSQL and FastAPI with Pydantic explicitly selected; implementation details open.

8. [Database schema](design-questions/08-database-schema.md) - S1–S11 layouts, S12 original-schedule storage and S13 indexes agreed; atomic S12 concurrency and explicitly recorded gaps remain open.

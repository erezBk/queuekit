# Assignment Plan

## Resume here

- **Branch/phase:** `impl/server-gaps`; two-worker proof and runtime timeouts are implemented and verified. Existing specs 00–06/dashboard remain the baseline.
- **Current scope boundary:** user explicitly redirected the initial four-task request: **do not implement DLQ or autoscaling in this session**. DLQ output is the [clear agreed future-session specification](gap-tasks/dlq.md) only; no DLQ runtime/tests/CLI/topology. Autoscaling owner proposal remains unaccepted and deferred in [topic 12](design-questions/12-worker-scaling.md#current-session-deferral--2026-12-04).
- **Latest verification:** fresh `python3 scripts/check-spec06.py` exited 0 in `queuekit-spec06-990e6d269994`: **140 tests in 403.71s**, Ruff lint/format (59 files), query plans, all earlier Compose journeys/restart plus renewable-action timeout/successful retry and independent success/failure cleanup. Runtime/test source stayed unchanged afterward; only documentation evidence changed. No frontend-specific checks rerun.
- **Targeted evidence:** two-worker negative control failed, then two held workers passed (1 test in 9.21s). Timeout test failed before implementation, then initial check passed in 9.49s; expanded checks passed 8 in 58.22s and 3 in 27.27s. All used disposable real services and independently confirmed cleanup. See [two-worker task](gap-tasks/two-workers.md) and [timeout task](gap-tasks/job-timeouts.md).
- **Agreed timeout:** configurable positive finite 60s per-attempt monotonic execution budget; actions/checkpoints/outage pauses count, queue/backoff/finalization do not. Ordinary `execution_timeout` failure/retry/exhaustion preserves attempts, batch prefix, lease/token authority and uncertain-write reconciliation. [Agreement/evidence](nice-to-have/job-timeouts.md#agreement--2026-12-04); local interview note requested and written in ignored `interview-prep/job-timeouts.md`.
- **Agreed future DLQ:** malformed prompts and PostgreSQL-confirmed missing jobs only; confirmed persistent mandatory republish to durable quorum `<work-queue>.dlq` before original ack, accepting duplicates; fixed 1,000 ready-message/10 MiB body reject-publish limits, no TTL/eviction; allowlisted diagnostics/original bytes; bounded inspection/raw bytes opt-in and explicit discard-next-N, no redrive/API/UI. Accepted seams include a bounded transport post-confirm/pre-ack subprocess gate. Policies are settled; implementation is explicitly deferred.
- **Current submission focus:** user redirected remaining time to `DECISIONS.md` and `AI_USAGE.md`. Both are now concise submission summaries matching the brief, with current trade-offs, concrete AI corrections and recorded verification. Full AI development history is archived in `docs/ai-usage-history.md`. Documentation only; no new application/test changes or suite rerun.
- **Awaiting input/next:** user review of the submission documents; no feature work is planned. DLQ/autoscaling remain unimplemented. Future sessions may resume only when requested; do not automatically create a chat. The more-time section prioritizes the existing PENDING delivery-loss repair gap as a future improvement, not implementation scope.
- **Standing baseline:** PostgreSQL/FastAPI/direct SQL, current API and claim/recovery/checkpoint contracts; JobLog is best-effort structured JSON process output only, with no log persistence/table/retention/API. Logging failures must not affect business outcomes. No frontend controls in gap scope.
- **Other deferred scope:** post-publication PENDING repair (Q3), aging, policy/admin controls, maintenance-progress monitoring and general byte ceilings. UI ideas stay in [backlog](ui-ideas.md). Prior client/operational evidence stays linked in the [system design](system-design.md), [coverage audit](assignment-coverage.md) and topic/spec records.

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
[job runtime timeouts](nice-to-have/job-timeouts.md), plus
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

# Assignment checklist coverage

Reviewed 2026-12-04 against the original assignment PDF, pages 6–7, current source
`b3a1df6`, tests, and recorded spec/client verification evidence. This is a source
and evidence audit; the runtime suite was not rerun for this review. It does not
authorize new implementation or accept any new policy.

## Must Have

| Assignment item | Current coverage | Evidence / qualification |
| --- | --- | --- |
| Python 3.11+ | Implemented | Python 3.15 runtime in Dockerfile and pyproject.toml satisfies the minimum; running under Python 3.11 itself is not supported. |
| Web framework | Implemented | FastAPI routes in src/queuekit/api.py. |
| Relational database for persistence | Implemented | PostgreSQL, migrations and direct SQL Store in src/queuekit/persistence.py. |
| Queue/cache technology | Implemented | Durable RabbitMQ quorum queue in src/queuekit/broker.py. |
| Separate worker process | Implemented | python -m queuekit.worker, separate Compose service; HTTP completion process test. |
| Exponential backoff, three attempts | Implemented | Defaults: immediate first claim, then 30s and 60s delays; stored budget three. tests/test_retry.py verifies default delays/exhaustion; tests/test_schedule_http.py exercises processing. |
| Priority-based processing | Implemented with agreed limitation | Outbox ordering and fresh broker selection prioritize higher values; non-preemptive, idle-only receiving. tests/test_control_transport.py proves ordered selection and A/C/B execution. Native returned messages have an explicitly accepted priority exception; no global handler-start/completion order across workers is guaranteed. |
| Job cancellation | Implemented | Pending/scheduled cancellation, conflict handling and claim/scheduler races in tests/test_controls.py. |
| Containerized API and worker | Implemented | Dockerfile/docker-compose.yml; recorded fresh full Compose gate in spec 06. |
| At least six meaningful tests, covering named areas | Implemented | Submission/retrieval and completion: tests/test_http.py; failure/retry: tests/test_retry.py and test_schedule_http.py; cancellation: test_controls.py; idempotency: test_http.py and test_persistence.py; priority: test_control_transport.py. Latest client evidence records 128 backend tests; count alone is not the coverage claim. |

No entirely missing must-have item was found. The priority limitation remains
visible rather than being represented as unrestricted strict ordering.

## Should Have

| Assignment item | Current coverage | Evidence / qualification |
| --- | --- | --- |
| Scheduled jobs | Implemented | Shared durable scheduling for initial future jobs and retries; tests/test_scheduling.py and test_schedule_http.py. |
| Worker crash recovery | Implemented | Renewable leases, per-claim tokens, independent expired-claim recovery, retry/exhaustion. tests/test_recovery.py and test_recovery_process.py; spec 04 composed journey. |
| Structured JSON logging with job context | Implemented, including structured JobLog model | src/queuekit/runtime.py formatter and role events emit JSON to stderr, not a DB log model. tests/test_logging.py observes actual worker output including job/worker/attempt context; spec 06 verifies all roles. Job-associated records now use the five-field JobLog output model; persistence is explicitly excluded. |
| Graceful shutdown: finish current job before exit | Implemented with bounded behavior | Signals stop new receives and allow active work to finish with renewals for up to 15s by default. After the bound, local work is cancelled and durable lease recovery takes over. tests/test_recovery_process.py covers both successful completion and bound-exceeded abandonment. This does not guarantee every arbitrarily long job finishes before exit, so it is qualified against the assignment's literal wording. |
| Health endpoint with queue statistics | Implemented | GET /health reports dependency status, broker ready depth, job counts, outbox count and fresh worker modes; tests/test_health.py/test_presence.py and spec 06. |

No entirely absent should-have item was found. Unconditional finish-before-exit
is not implemented; bounded draining is the existing agreed policy, not a newly
discovered unplanned feature.

## Nice to Have

| Assignment item | Current coverage | Planning / evidence |
| --- | --- | --- |
| Multiple concurrent workers | Implemented capability; process-level verification gap | Independent shared-queue workers and atomic DB claims support multiple processes. test_persistence.py races two worker identities and proves one owner per job. Compose defaults to one worker. No dedicated two-live-worker simultaneous-job execution test/demo was found; no autoscaler exists or is required by this item. |
| Batch progress | Implemented | Durable ordered checkpoints, percentage in GET/list, completion summary, automatic resume and manual reset. tests/test_batches.py, test_batch_http.py and test_batch_process.py; spec 05. |
| Job timeout enforcement | Not implemented; no concrete design/spec | Renewals let a healthy long-running handler continue indefinitely. Lease, DB/broker, outage and shutdown bounds are not an execution timeout. The feature had only been mentioned/excluded, without a dedicated backlog note; now tracked in nice-to-have/job-timeouts.md. Duration, per-attempt versus total-job scope, cancellation/isolation, error and retry behavior remain unselected. |
| Dead letter queue for poison messages | Not implemented; deferred design backlog | nice-to-have/dlq.md already records candidate cases, handoff, redelivery, retention and redrive questions. No accepted implementation spec. Broker has no DLX configuration; malformed prompts are logged/acknowledged. Persisted exhausted FAILED jobs are not a poison-message DLQ. |

## What remains

- Missing features: runtime timeout enforcement and a poison-message DLQ.
- Concrete planning gap: runtime timeout policy and implementation spec.
- Verification gap: simultaneous execution by at least two live worker processes.
- Existing requirement qualifications: bounded graceful shutdown and the accepted
  native returned-message priority exception. Neither is a new agreement.
- Queue-load autoscaling is outside all three assignment lists; multiple-worker
  support does not imply automatic capacity management.

## Job Log clarification — historical before implementation

The PDF's Data Model section (pages 4–5) recommends an optional Job Log containing
an associated job, level, message/metadata and timestamp. **That model is not
implemented.** No JobLog Python model, job_logs table, DB logging handler or log
retrieval API exists. Existing job_attempts rows record execution outcomes, not
general info/warning/error messages.

Python logging.LogRecord objects are formatted by JsonFormatter and emitted to
stderr by logging.StreamHandler. Output has timestamp, severity, event and available
job/worker/attempt context; Docker can collect it. No application-owned durable,
queryable per-job log store is provided.

The JSON logging should-have does not explicitly mandate a DB table or reference
the Job Log model. Treating process JSON output as satisfying that wording is our
interpretation; it does not establish that the recommended Job Log model is done.
The earlier chat summary omitted this additional optional gap. It is now tracked
in [Job Log model](nice-to-have/job-logs.md); no design or implementation is
accepted by this clarification. A log retrieval API is a possible design choice,
not an explicit assignment requirement.

See [spec 06 evidence](specs/06-operate-and-submit-the-system.md#completion-evidence-and-limitations)
and [client evidence](design-questions/10-client-app.md#verification-evidence--2026-12-04)
for the prior executed gates and their limitations.

## Persistence is not an explicit requirement — 2026-12-04

Rechecked the original PDF at the user's request. Pages 4–5 put Job Log under
Data Model, mark it optional but recommended, and list associated job, level,
message/metadata and timestamp. Page 6 requests structured JSON logging with job
context. Neither passage explicitly requires persisting logs, a database table,
a retention period or a log retrieval API. The relational database requirement
explicitly concerns job persistence.

Persistent PostgreSQL job_logs is an architectural proposal inferred from the
Data Model placement, not a stated assignment requirement. A missing table alone
must not be treated as proof of noncompliance. Existing structured output already
contains the recommended categories of information when job context is available;
whether to add durable per-job storage is an optional scope choice. The user has
not accepted the storage destination. The accepted failure-isolation policy still
stands if durable logging is pursued.

## Final logging scope — 2026-12-04

User selected a structured Job Log model for existing JSON process output and
explicitly excluded all planning/implementation of application log persistence.
This supersedes the storage proposals and open storage questions above. No DB
log table, storage pipeline, retention or persisted-log retrieval is a gap in the
selected scope. The dedicated structured JobLog model is now implemented for job-associated
JSON output, preserving legacy fields. Verification is recorded in the job-log topic.

JobLog verification: full isolated gate exited 0, 128 tests in 310.03s plus Ruff,
Compose/restart/cleanup; targeted output tests passed 2/2 after deliberate red.

# Job Log model

## Job Log model — structured output only

Agreed 2026-12-04: use a structured Job Log model for logging, emitted through the
existing JSON process output. Do not plan or implement application-owned log
persistence: no job_logs table, database logging handler, storage pipeline,
retention system or persisted-log retrieval API. This supersedes the earlier
PostgreSQL storage proposal and all pending persistence planning.

Logging remains best-effort diagnostic output; failures must not roll back job
transitions, change business outcomes or cause action replay. Jobs and
job_attempts remain authoritative. Docker/runtime collection of stderr remains
external to the application. The user accepted the five-field model and explicitly
requested implementation and regression testing. JobLog is now integrated with the existing formatter;
verification evidence is recorded below.

## Model fields — accepted and implemented

User supplied the exact assignment excerpt and accepted a JobLog record with job_id
(UUID identifying the associated job), level (info/warning/error), message (text),
metadata (JSON object with safe diagnostic context), and timestamp
(timezone-aware UTC event time). Reference the job by ID rather than embedding its
payload or full Job object. No persistence or additional log identifier is needed.

For example: job_id identifies the completed job, level is info, message says
outcome_recorded, metadata may contain worker_id and attempt_token, timestamp records
when the event occurred. Metadata must exclude payloads, credentials and keys.

The formatter adds level/message/metadata to job-associated events, retaining
existing severity/event and top-level context for compatibility. Messages use the
existing stable event names. Metadata contains only the existing allowlisted safe
context, with role and module. Process-wide records without a job remain
ordinary operational logs rather than requiring a fabricated associated job.

## Historical discussion — superseded where conflicting

## First question: should lifecycle logs commit with the state change?

Historical initial proposal, superseded by the agreement below: store selected lifecycle events in PostgreSQL in
the same transaction as the job transition. Keep operational diagnostics in the
existing stderr JSON stream. Do not attach a database-writing handler to every
Python logging call.

For example, completion updates the job, finalizes attempt history and inserts a
job_completed log atomically. A rollback leaves neither completion nor its log;
a committed transaction whose reply was lost retains both. Reconciliation should
observe that transition without appending another completion event. Logs describe
committed state; they do not become a second source of lifecycle authority or
prove exactly-once external effects.

Benefit: no successful transition silently lacks its selected durable log, and no
log incorrectly claims a rolled-back transition happened. Existing transaction
boundaries and state guards are suitable integration points.

Cost: one additional insert for each selected event, added storage, and failure to
insert the log rolls back the associated transition. It can therefore delay job
progress or completion persistence even when the action already ran. Existing
uncertain-write reconciliation must remain intact; replaying actions solely to
repair logs would be unsafe. Exact retry/failure tests remain to be agreed.

Alternative: write after the job transaction on a best-effort basis. Logging
failure then does not roll back the transition, but a crash or outage between the
two writes can permanently lose the event. Reliable asynchronous persistence
would need durable intent and a publisher/consumer path, adding machinery for
this small feature.

Proposed first scope is selected job lifecycle events rather than every debug,
heartbeat or transport event. Exact event coverage is a subsequent question.

## Agreed policy — diagnostic logs must not roll back business operations

On 2026-12-04, after discussing diagnostic versus required audit records, the user
accepted diagnostic, best-effort job logs. This supersedes the initial atomic-log
recommendation above.

- Failure to persist a job log must not roll back a job transition, turn a
  successful job operation into a failure, or cause an external action to repeat.
- Jobs and job_attempts remain authoritative. Job logs supplement troubleshooting;
  they are not a required business/audit ledger.
- Missing entries during crashes or logging/storage failures are an accepted cost.
  There is no completeness or exactly-once log delivery guarantee.
- Preserve existing JSON process logging. Persistent-log failure handling must
  avoid recursive logging failures and preserve ownership/reconciliation rules.

The reason is proportionality: the optional informational log model does not
justify making business success depend on logging availability. Same-transaction
logs offer stronger completeness but couple log failures to job persistence;
reliable asynchronous delivery adds machinery not yet justified or agreed.

This agreement selects failure behavior, not a specific background queue, buffer,
retry strategy, timeout, or database-write integration. Those mechanics must keep
logging failures isolated and bounded without compromising worker leases/shutdown.

## Historical storage destination proposal — rejected by scope decision

User asked where job logs will be persisted. Recommendation: a new job_logs table
in the existing PostgreSQL database, linked to jobs. Persistent job logs are not
implemented today; current JSON output goes to stderr/Docker logs.

Use separate best-effort log writes rather than including log insertion in the
business transaction. The same database can host both while transaction boundaries
isolate a log failure from committed job state. Exact write scheduling, bounds and
schema remain unresolved.

Reasons: existing persistence infrastructure, direct per-job querying and no new
service for a small assignment. Trade-offs: log volume shares DB resources with
business data, and a PostgreSQL outage can prevent diagnostic persistence too.
A separate log service provides isolation/search features at additional operational
cost; ordinary files require their own retention and querying arrangements. This
is an architectural comparison, not a selected external product.

The user subsequently excluded persistence. This proposal is no longer active;
see the agreed structured-output-only scope above.

## Implementation and verification — 2026-12-04

JobLog lives in src/queuekit/job_logging.py with UUID job reference, constrained
level, message, metadata and timezone-aware timestamp. JsonFormatter creates it
for records with a non-null job_id, serializes UUID/time values as JSON, and
retains prior top-level fields. Ordinary process-wide records are unchanged.
Existing StreamHandler failure isolation remains; no database/migration/action
path is modified. Model validation/formatting errors are handled by the logging
handler, not by business transactions.

Existing approved seams are reused: real HTTP/production role output with real
PostgreSQL/RabbitMQ. The production-worker logging test now asserts the new fields,
metadata and UTC time. It first failed with KeyError: level (one failed, one passed),
proving sensitivity before implementation.

Full gate: `python3 scripts/check-spec06.py` exited 0 in isolated project
`queuekit-spec06-29e52ae4854b`: **128 passed in 310.03s**, Ruff lint and format
(56 Python files), representative query plans, all spec 01–06 Compose journeys,
three-role JSON logs, recovery/batches, retained-volume restart and independently
confirmed success/failure cleanup passed. The runtime/test source snapshot was
unchanged after this successful gate; subsequent edits only record evidence.
Targeted logging tests separately passed 2/2 in 12.05s after the deliberate red.
No frontend code changed; no frontend-specific checks were rerun.


Application log persistence, retrieval and retention are excluded, not deferred.


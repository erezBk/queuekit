# Design Decisions

### EREZ
This document was written during my design phase with Codex. and was revised for correction by Codex prior to submitting it.
Every decision was carefully considered until I fully understand the Trade-offs.
In this project, I was a partner but also a student. 

QueueKit uses PostgreSQL as the authority for job state and RabbitMQ as a transport
for job-ID prompts. FastAPI, workers and a single maintenance process share one
codebase but run independently. The design favors explicit ownership and durable
recovery over exactly-once execution claims.

## 1. Job Pickup Strategy

**Approach chosen:** submission saves the job and an outbox publication intent in
one PostgreSQL transaction. Maintenance publishes persistent, mandatory RabbitMQ
messages and marks an intent published only after positive confirmation. Duplicate
publication is allowed. An idle worker receives one prompt, locks the job row and
atomically checks PENDING status and remaining budget, installs a fresh ownership
token/lease, increments attempts and inserts matching attempt history.

**Why:** an outbox avoids the API's database/broker dual-write gap. The database
claim makes competing or duplicate prompts safe: only one worker can acquire the
currently eligible job. Queue receipt alone never authorizes execution.

After claim commit, the worker attempts acknowledgement before running the action.
If acknowledgement is uncertain, it closes the connection rather than blindly
retrying a delivery tag; a valid owner may still execute. Lease recovery handles a
crash after acknowledgement. Known noneligible jobs are acknowledged without
execution. Malformed and authoritatively missing-job prompts are currently logged
and acknowledged; the planned DLQ is not implemented.

**Trade-offs:** extra database writes and an outbox publisher, plus possible duplicate
messages. A committed claim consumes an attempt even if the worker crashes before
the handler starts. Tokens protect database writes, not external side effects.

Submission idempotency is separate: a unique key with matching original input
returns the existing job; changed input returns 409. Immutable requested schedule
is retained for comparison. Keys remain bound for the job's lifetime, exceeding
the required 24 hours; there is no cleanup/reuse policy yet.

## 2. Worker Crash Recovery

**Approach chosen:** renewable database leases and a UUID token per claim. Defaults
are a 30s lease, renewal every 10s and recovery scans every 5s. Attempt-owned writes
lock the job before sampling database time and require the matching, unexpired
token. A conservative local monotonic deadline stops progression on ownership loss.

**Why:** a lease lets abandoned work recover; the token prevents an old worker from
saving over a replacement attempt. Presence reports are observational and never
grant ownership. One maintenance process owns recovery, independently of workers.

**If a worker crashes mid-job:** renewals stop. Recovery locks and rechecks the same
expired claim, records `lease_expired`, clears ownership and schedules backoff if
budget remains, or marks the job FAILED on exhaustion. Attempts are not charged a
second time. The scheduler later promotes due work to PENDING and creates an outbox
intent atomically; the next worker receives a new token.

A connection error does not prove rollback. Uncertain claims, renewals, checkpoints
and outcomes are reconciled through a fresh locked read that waits for the original
transaction. Execution resumes only after ownership is confirmed; an uncertain
completion does not rerun the action. During observed DB failure, progression pauses
within the existing lease/outage bounds. This costs heartbeat writes, reconciliation
logic and recovery latency; it cannot guarantee exactly-once external effects.

Shutdown stops new receives and allows a configurable 15s drain with renewals.
After that bound, local work is cancelled and recovery takes over. This deliberately
does not promise to finish an arbitrarily long job before process exit.

Runtime timeout is a separate fixed budget: `QUEUEKIT_JOB_TIMEOUT_SECONDS` defaults
to 60s per attempt. Actions, batch checkpoints and DB pauses count; queue waits,
backoff and final saving/reconciliation do not. Expiry records `execution_timeout`
through ordinary ownership-checked failure/retry. Finalization retains its existing
bounds, so an uncertain successful commit is not converted into a timeout. Async
cancellation is cooperative and cannot undo issued effects or stop blocking CPU code.

## 3. Priority Queue Implementation

**Approach chosen:** one shared durable RabbitMQ quorum queue, with priorities 1–3
mapped directly (3 is highest). Outbox publication sorts by priority descending,
then intent creation time and ID. Workers pull only when idle, with one unresolved
prompt and no private waiting buffer. Scheduling controls eligibility; priority
selects among available prompts. Running jobs are not preempted.

**Why:** native broker selection avoids implementing custom reservation/recovery
across several queues. A retained local broker volume supports ordinary restarts.
This is a single-node demo, not an HA deployment.

**Trade-offs:** publication delay means there is no global ordering over all DB
PENDING jobs. RabbitMQ's native returned-message behavior can let a returned
lower-priority prompt precede a higher-priority one; strict priority is therefore
qualified on recovery paths. Concurrent starts/completions can reorder, and
sustained high-priority traffic can starve low-priority work. Aging and retry boosts
are not implemented. Equal-priority ordering uses the broker's ordinary FIFO behavior
without restoring original order after redelivery.

## 4. Retry Backoff Strategy

**Approach chosen:** persist retry eligibility in PostgreSQL rather than sleeping
inside a worker or maintaining a second broker delay mechanism. Initial scheduling
and automatic retries share the SCHEDULED-to-PENDING scheduler path.

**Timing:** three total attempts per cycle by default: immediate first attempt,
then 30s and 60s after the preceding failure/recovery transition. These are earliest
eligible times, not pickup guarantees. The base is configurable; multiplier is 2.
No jitter is added, accepting synchronized retry bursts for this demo.

Each job stores its attempt budget. Failure atomically finalizes the matching
attempt and schedules backoff or terminal FAILED; it never increments attempts
again. An explicit manual retry requires the current `expected_retry_cycle`, starts
a new cycle and retains history. This prevents a delayed duplicate request from
accidentally granting another cycle. It preserves the stored budget and resets
current-cycle results, errors, timestamps, attempts and batch progress.

Batches checkpoint an ordered completed prefix after each item. Automatic retries
resume it; manual retry resets it. An action can repeat if it succeeds before its
checkpoint commits. Real providers would need stable action idempotency keys for
non-repeatable effects; the current handlers are mocks.

## 5. One Thing I Would Do Differently With More Time

### EREZ:
I would have put more effort, much more effort, in reading the specification before the implementation. 
In that regard, I trusted Codex that he would follow all the design decisions that we took in the system design paper. Given how consistent he is with execution, I think this was a reasonable decision given the time I left for implementation. 
I would Read much more of the code That's for sure. :)
I would have been much more engaged with the code design and structure. 
I would have Implement the DLQ & The policy for opening or for adding or removing workers in response to the pressure in the queue. 
I would have made the frontend much more capable so that you would be able to experience and test the system functions in a real sense.


### CODEX:
I would add a bounded repair path for jobs stranded in PENDING after delivery loss.
The outbox retries unpublished intents, and leases recover PROCESSING jobs, but a
prompt lost after confirmed publication and outbox completion can leave a PENDING
job indefinitely. Durable RabbitMQ reduces that risk; it does not close this gap.

Repair needs concurrency-safe republication, protection against duplicate storms
and real failure tests. I deferred it to keep the delivered lifecycle and recovery
behavior verifiable within the assignment. It would improve liveness before adding
optional autoscaling. [The backlog](docs/nice-to-have/pending-delivery-repair.md)
retains the design questions; no repair loop is implemented.

## Supporting choices and scope

- **Explicit SQL:** Psycopg/SQL and migrations keep transaction boundaries and locks
  visible behind a shared Store interface. This trades ORM convenience for direct
  control and responsibility for mapping/queries. Versions are pinned in the project.
- **Separate roles:** API, one-action workers and one maintenance process keep HTTP
  and worker scaling independent of publishing/scheduling/recovery. Multiple
  maintenance replicas would need additional coordination. Two real workers are
  tested with simultaneous action gates, distinct owners and one success per job.
- **Operations:** dependency-free liveness is separate from bounded diagnostic
  health. A shared, disposable probe subprocess bounds driver cleanup. Unknown
  metrics remain unknown; broker depth counts prompt copies, not unique jobs.
- **Logging:** structured JSON process output includes JobLog context. Logging is
  best-effort and does not participate in business transactions. No log persistence,
  retention infrastructure or persisted-log API is implemented.
- **Dashboard:** Vue/TypeScript uses health SSE and job polling. A bounded 1–100-job
  workload burst uses ordinary job/outbox submission plus one atomic receipt table
  for retryable whole-burst acceptance. It is a demo, not an HTTP load benchmark.
- **Limits:** all actions are simulated; report URLs do not identify generated files.
  History/worker rows are retained, and general body-size limits remain a gap.
  DLQ has an agreed specification only. Autoscaling is not implemented.

## Verification

The last complete isolated `python3 scripts/check-spec06.py` run exited 0:
**140 tests in 403.71s**, Ruff lint/format, representative query plans, all Compose
journeys including timeout/retry and retained restart, and independently checked
resource cleanup. Tests use real PostgreSQL/RabbitMQ, HTTP and separate processes;
controlled gates and actual COMMIT-reply loss exercise ownership and ambiguity.
This is finite correctness evidence, not a throughput, HA or exactly-once guarantee.
No application/test changes were made during this documentation cleanup, and that
suite was not rerun for prose-only edits.

See [test coverage](tests/README.md), [requirement coverage](docs/assignment-coverage.md)
and the [system design](docs/system-design.md) for detailed contracts and evidence.

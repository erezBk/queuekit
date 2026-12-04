# QueueKit

Distributed background jobs with PostgreSQL as lifecycle authority and RabbitMQ as
execution transport. Specs 01–06 implement immediate/scheduled mock email, webhook, report and batch
jobs, durable idempotency, leased execution, exponential failure retry and guarded
manual retry, filtered listing, waiting-job cancellation and expired-claim recovery. Diagnostic health reports dependencies, fresh capacity and work statistics. A Vue 3 / TypeScript / Vite / Tailwind admin dashboard visualizes live health and lets reviewers submit and control jobs.

![QueueKit admin dashboard showing the live system topology and job controls](admin-dashboard.png)

## Admin dashboard

Follow [Run](#run) to start the complete application, then open the dashboard at
[localhost:5173](http://localhost:5173). The optional `client` Compose service
serves a production build through Nginx and proxies `/api/` to FastAPI on the same
origin, including unbuffered SSE. Its host port is `QUEUEKIT_CLIENT_PORT` (default
5173).

For frontend development, start the backend, then use Node 22.12+ (Node 24 LTS
recommended):

```sh
cd client
npm ci
npm run dev
```

Stop the containerized client before using the Vite server on the same port.
Vite proxies `/api/` to `http://127.0.0.1:8000`; override `QUEUEKIT_API_TARGET`
in `client/.env.local` if the backend listens elsewhere. `npm run build` checks
TypeScript and creates the production bundle; `npm run preview` serves it on 4173
with the same API proxy. Package versions are locked in `client/package-lock.json`.

The dashboard offers:

- Dark mode by default, with a sun/moon theme toggle in the header. The selected
  light/dark theme is saved locally and applied before the app renders.

- A system canvas showing the exact health statistics. Worker presence is
  aggregate idle/busy/draining counts; unknown values are `—`, not zero.
  Disconnected/stale observations are explicitly labeled.
- `GET /health/stream`: named `health` SSE events with the same JSON schema as
  `GET /health`. A shared loop samples only while subscribed, waits two seconds
  after each bounded collection, and retains one latest snapshot per subscriber.
  Unavailable health is event data, not a failed HTTP stream. Reconnect requests
  receive fresh snapshots; there is no event history or replay cursor.
- Job listing with status/type filters, pagination, manual refresh and configurable
  2/5/10/30-second polling or pause. Polling waits for the previous request to
  finish. New job and Inspect use keyboard-accessible modal dialogs.
- Single-job submission with priority, optional local-time scheduling and JSON
  payloads; cancellation for pending/scheduled jobs and guarded retry for failures.
- **New job → Test workload**: choose per-type counts totaling 1–100 and a priority.
  The server generates ordinary mock payloads and atomically accepts all jobs,
  publication intents and a durable workload receipt. This is a one-time burst
  demonstrating queue processing, not an HTTP capacity benchmark.

`POST /workloads` accepts, for example:

```json
{"request_id":"00000000-0000-4000-8000-000000000001","counts":{"email":10,"report":20},"priority":1}
```

New acceptance returns 201 with `request_id`, `total`, `job_ids`, `replayed:false`.
The same request ID and normalized input return 200 with the same IDs and
`replayed:true`; changed input returns 409. The receipt and all jobs commit in
one bounded transaction, so there is no partially accepted burst. On an uncertain
503/network response, resend the same request ID and input. The UI freezes that
attempt across modal closes and retains its identity for retry while the page is
open. Reloading loses an unconfirmed UI attempt: inspect existing work before
starting another. Receipts are retained without cleanup, like existing job history.

All job actions remain mocked. The dashboard is a local reviewer tool with no
authentication; Compose binds its host port to loopback.

Browser checks against an already running dashboard/backend:

```sh
cd client
npx playwright install chromium
npm run test:e2e
```

These tests submit a few real mock jobs, including one scheduled job they cancel.
Use a disposable stack for clean test data. Set `DASHBOARD_URL` to test another
dashboard origin. The backend gate (`python scripts/check-spec06.py`) includes
the new real-HTTP SSE/workload tests in its isolated database setup.

## Run

Install and start Docker with Compose v2. The locked image contains Python 3.15.2,
uv 0.13.12 and all runtime/test dependencies; no host Python packages are needed.
From the repository root, start the backend and admin dashboard together
(copy `.env.example` only on a fresh checkout):

```sh
cp .env.example .env
docker compose config --quiet
docker compose build app client
docker compose up -d --wait --wait-timeout 180 postgres rabbitmq
docker compose up -d --wait --wait-timeout 180 api worker maintenance client
```

Open the **admin dashboard** at [localhost:5173](http://localhost:5173) and the
**API documentation** at [localhost:8000/docs](http://localhost:8000/docs).
The client runs as a production build in Docker; Node.js is only needed for
[frontend development](#admin-dashboard). After client source changes, rebuild
with `docker compose build client` and rerun the startup command above.

For a backend-only setup, omit `client` from the build and startup commands.

The `migrate` prerequisite applies Yoyo SQL migrations before any application role
starts. Failed migration blocks startup. Run migrations again safely with:

```sh
docker compose run --rm --no-deps -T app python -m queuekit.migrate
```

The API listens on [localhost:8000](http://localhost:8000); PostgreSQL and RabbitMQ
are accessible only on the Compose network. Local example credentials are in
`.env.example`. Use URL-safe credentials; real `.env` files are ignored. Existing
volumes retain their original initialization credentials when `.env` changes.

```sh
curl -s http://localhost:8000/health/live
curl -s http://localhost:8000/health
curl -i http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: spec01-demo' \
  -d '{"type":"email","payload":{"to":"user@example.com","subject":"Hello","body":"Welcome"}}'
curl -s http://localhost:8000/jobs/JOB_UUID
```

Poll GET until `status` is `completed`; normal mock email takes 1–3 seconds, plus
pickup/publication time. The completed response contains `result.message_id`,
attempts 1, retry_cycle 1, max_attempts 3, lifecycle timestamps and null error/progress.
A new submission returns `201` and `Location`. The same key and validated input
returns `200` with the current existing job; changing input returns `409`.
No key creates independent work. If submission returns `503`, it may have committed:
retry the same input with the same key. Keys are retained for the job's lifetime.

Watch contextual JSON worker/publisher logs:

```sh
docker compose logs -f api worker maintenance
```

Normal shutdown retains storage:

```sh
docker compose down
```

Do not use `down -v` on development storage to fix startup problems. Workers stop
receiving and drain current work for up to 15 seconds while renewing ownership.
At the bound they stop local work; independent maintenance later recovers expired claims.

## Scheduling and retry

Add an aware RFC3339 `scheduled_at` to email or webhook submissions. Future jobs
remain `scheduled` with zero attempts until DB eligibility; omitted/null/past dates
are immediately `pending`. Webhooks accept `{"url":"https://example.com/hook","data":{}}`,
sleep 1–2 seconds and simulate 80% success / 20% failure without outbound HTTP.
Success returns `{"status_code":200}`. A failure retains a safe error while waiting;
the next claim clears it. The default three total claims have 30s then 60s backoff.

After `failed`, start one new cycle with the cycle number retrieved from GET:

```sh
curl -i http://localhost:8000/jobs/JOB_UUID/retry \
  -H 'Content-Type: application/json' \
  -d '{"expected_retry_cycle":1}'
```

A successful command returns `200` with the reset Job. A stale/ineligible command
returns `409 retry_conflict` with current status/cycle. Retry preserves ID, payload,
priority, original schedule, stored budget, key binding and historical attempts.
On `503`, the command may have committed: GET the job, and retain the original
`expected_retry_cycle` if resending. Never refresh it automatically.

## Inspect and cancel queued work

```sh
curl -s 'http://localhost:8000/jobs?status=pending&type=email&limit=20&offset=0'
curl -i -X POST http://localhost:8000/jobs/JOB_UUID/cancel
```

Listing returns full Job items, limit, offset and next_offset. Status/type filters
combine with AND; limit is 1–100 (default 20), offset is nonnegative (default 0).
Unknown/repeated query keys and malformed values return 422. Pages sort by
created_at DESC, id DESC independently of execution priority. They fetch one extra
row without a total count; inserts/state changes can shift later offset pages.
All four job types support submission, retrieval and filtering.

Cancel takes an empty body and returns 200 after committing pending/scheduled to
cancelled. Repeating it returns the original finished_at. Processing/completed/
failed jobs return 409 job_not_cancellable; active work is never interrupted.
Cancellation preserves prior error, timestamps, retry budget/cycle and history;
it creates no attempt or publication intent. It also cancels automatic retry waits.
A matching keyed submission still returns that cancelled job. No broker connection
is needed: stale or late prompts are acknowledged without execution. A 503 may
mean cancellation committed: GET the current job; resending cancel is safe.

## Verify the complete system

```sh
python3 scripts/check-spec06.py
```

This runs all regressions, lint/format, representative listing EXPLAIN plans and
spec 01–06 Compose journeys plus runtime timeout/successful retry, including
killed-worker recovery, outage/drain safety,
listing/cancellation while work waits and
DB-only cancellation with RabbitMQ stopped. New HTTP/Store tests use an owned
database per scenario. Cancellation tests force claim/scheduler winners and actual
committed/rolled-back COMMIT reply loss. Separate Broker tests preload a fresh
confirmed mixed-priority backlog; a test-only externally released action gate
proves one real worker continues A, then selects high-priority C ahead of waiting B.
Receive/claim/heartbeat/finalization remain production code. Returned prompts retain
the native priority exception; no ordering of concurrent completions is asserted.
Existing indexes are retained; the plan probe demonstrates scans/sorts on 2,000
fixture rows, without promising large-data latency. Offset depth and payload bytes
remain unbounded by a performance policy.

## Demonstrate two workers

```sh
docker compose up -d --scale worker=2 worker
# Submit jobs through POST /jobs or the dashboard workload burst.
docker compose ps worker
# Deterministic proof in fresh owned PostgreSQL/RabbitMQ storage:
python3 scripts/check-gaps.py tests/test_recovery_process.py -k two_workers
```

The proof holds two actions at existing test-only TCP gates simultaneously, checks
both HTTP PROCESSING states and distinct committed worker identities, and leaves a
third job selectable in RabbitMQ until capacity is released. It accepts either
arrival order and checks exactly one successful attempt per job. It does not
benchmark speed or imply completion ordering. The targeted harness builds a source
snapshot and independently verifies cleanup of its random project's resources.

## Earlier milestone harnesses


```sh
python3 scripts/check-spec02.py
```

This runs the full suite and all spec 01 demonstrations, plus scheduled completion,
injected fail-once success, three-claim exhaustion, guarded manual retry, and
broker-down scheduler restart/promotion with eventual restored delivery. The demo
uses base 1s and poll 0.1s; Store tests separately prove default 30s/60s deadlines.
Only the test worker entry point injects outcomes keyed by ID/cycle/attempt;
production entry points keep independent random outcomes and real 1–2s delays.

The original baseline command remains available:


```sh
python3 scripts/check-spec01.py
```

The host needs Python 3.11+ and Docker/Compose only. The command builds a uniquely
named locked image, creates a random Compose project with empty volumes, applies
migrations twice, and runs pytest against real PostgreSQL/RabbitMQ. Test data uses
a separate database from the subsequent three-role Compose demonstration. No bind
mounts or development volumes are used. It then demonstrates completion/replay/
conflict, broker-independent acceptance and reconnection, dependency-free liveness,
safe DB errors, clean shutdown and migration-failure gating. All operations and
polls have finite deadlines. It removes only its own project volumes/image, on
success or failure. Failure prints service status and recent logs.

Tests cover public HTTP, production persistence operations and production broker
operations. The uncertainty tests forward a real COMMIT, drop the caller connection
and hold the original server transaction behind a deferred trigger/advisory-lock
barrier. Reconciliation must wait for that transaction; a simple exception stub
would not prove this. Test action timing can be fixed within 1–3 seconds, and lease
intervals shortened, while the actual database clock remains authoritative.
See [test coverage](tests/README.md) and [spec evidence](docs/specs/01-submit-and-complete.md).

For application tests on an **already migrated disposable** project:

```sh
docker compose -p DISPOSABLE_PROJECT run --rm --no-deps -T app \
  python -m pytest -q -p no:cacheprovider
```

The tests create jobs/worker history and temporary queues and install isolated fault
controls. Run the fresh-project harness above to avoid adding test data to ordinary
storage. No CI platform is added.

## Environment smoke checks

```sh
sh scripts/check-environment.sh
```

This older infrastructure probe checks disposable SQL/migration apply/rollback,
quorum broker confirm/ack/priority and restart persistence. **It restarts the current
project's dependencies**, so run it without active application work. For an isolated
run, use `COMPOSE_PROJECT_NAME=queuekit-fresh sh scripts/check-environment.sh` with
an unused project name; remove only that disposable project's volumes afterward.
Spec 00 probes supplement application tests; they do not establish lifecycle safety.

## Configuration

Edit `.env` before Compose startup. Time values are seconds; defaults:

| Setting | Default | Purpose |
| --- | --- | --- |
| `QUEUEKIT_PORT` | 8000 | Host API port, loopback only |
| `QUEUEKIT_QUEUE` | queuekit.jobs | Shared durable quorum queue |
| `QUEUEKIT_MAX_ATTEMPTS` | 3 | Budget snapshotted into new jobs |
| `QUEUEKIT_DB_TIMEOUT` | 5 | Persistence deadline, including commit |
| `QUEUEKIT_BROKER_TIMEOUT` | 5 | Broker operations/close |
| `QUEUEKIT_RETRY_INTERVAL` | 1 | Dependency reconnect/idle polling |
| `QUEUEKIT_RECOVERY_INTERVAL` | 5 | Expired-claim scan, up to 20 candidates; one transaction each |
| `QUEUEKIT_SCHEDULER_INTERVAL` | 1 | Due scan interval, up to 20 rows per transaction |
| `QUEUEKIT_RETRY_BASE_SECONDS` | 30 | Exponential backoff base; multiplier 2, no jitter |
| `QUEUEKIT_LEASE_SECONDS` | 30 | DB ownership lease |
| `QUEUEKIT_HEARTBEAT_SECONDS` | 10 | Renewal interval |
| `QUEUEKIT_LEASE_MARGIN` | 1 | Conservative local ownership margin |
| `QUEUEKIT_OUTAGE_WAIT` | 10 | Maximum per-attempt outage/reconciliation wait |
| `QUEUEKIT_DRAIN_SECONDS` | 15 | Worker shutdown drain |
| `QUEUEKIT_JOB_TIMEOUT_SECONDS` | 60 | Fixed execution allowance per attempt; independent of lease renewal |
| `QUEUEKIT_PRESENCE_INTERVAL` | 10 | Periodic presence report, including idle/long work |
| `QUEUEKIT_PRESENCE_STALE_SECONDS` | 30 | Strict freshness age threshold; must exceed report interval |

Intervals must be finite and positive; heartbeat plus DB timeout must be shorter than lease minus
margin. Retry deadlines must fit the timestamp range; invalid configured budgets/delays
fail startup, and unrepresentable legacy attempts roll back without partial writes.
Existing jobs keep their budget and use current delay settings for future failures.
A longer timeout/outage/drain setting never extends ownership. Application
SQL statement/lock waits are capped at three seconds; migration execution is capped
at 60 seconds. Psycopg cancellation cleanup can add up to ten bounded seconds after
an operation deadline. An independent lease watchdog stops local handler progression
while cleanup finishes. If increasing worker drain/broker bounds, also increase Compose's
worker `stop_grace_period` to allow cleanup (20 seconds by default).
Direct process entry points use libpq `PG*` variables and `RABBITMQ_HOST`,
`RABBITMQ_USER`, `RABBITMQ_PASSWORD`. Test controls `QUEUEKIT_EMAIL_DELAY_MIN/MAX`
can fix the mock delay within the normal 1–3 second range.

For local editing, use pinned uv 0.13.12:

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
```

No dependency versions changed for spec 01. The shared development image includes
locked test/lint dependencies and runs as a non-root user.

## Job runtime timeouts

Each attempt has a fixed monotonic execution budget, default 60s, configured with
`QUEUEKIT_JOB_TIMEOUT_SECONDS` before worker startup. This covers the action, all
batch items/checkpoints and DB-outage pauses; it starts after claim/ack handling.
Waiting in the queue or retry backoff does not count. Final saving/reconciliation
uses the existing lease/outage bounds, so total PROCESSING time can exceed 60s.

Expiry cancels cooperative execution and records safe `execution_timeout` through
ordinary failure/backoff/exhaustion. The attempt stays charged. A retry gets a new
budget; automatic batch retry resumes its saved prefix and manual retry resets it.
Lease/token authority still governs every write, and a shorter shutdown drain or
ownership loss stops local work. Unconfirmed outcomes are left to reconciliation/
recovery. Async cancellation cannot stop blocking CPU code or undo issued effects.
There is no per-job API override or lifetime deadline across retries.

```sh
python3 scripts/check-gaps.py tests/test_timeouts.py
```

## Architecture

```mermaid
flowchart TB
    dashboard["Admin dashboard · Vue 3 / TypeScript"]
    api["FastAPI API · jobs, workloads, health / SSE"]
    health["Diagnostic probe subprocess · read-only"]
    db[("PostgreSQL · lifecycle authority<br/>Jobs, attempts, outbox, workers, workload receipts")]
    queue[("RabbitMQ · durable quorum queue<br/>Job-ID prompts")]

    subgraph maintenance["Maintenance process · independent supervised tasks"]
        publisher["Outbox publisher"]
        scheduler["Due scheduler"]
        recovery["Expired-claim recovery"]
    end

    subgraph workers["Worker processes · scale independently"]
        worker["Claim / acknowledge · execute mock action<br/>Renew lease · checkpoint / finalize · report presence"]
    end

    dashboard -->|"HTTP commands / queries"| api
    api -->|"Responses / health SSE"| dashboard
    api <-->|"Accept jobs atomically / query / cancel / retry"| db
    api -->|"Collect diagnostic health"| health
    health -.->|"Observe jobs, outbox, worker presence"| db
    health -.->|"Inspect dependency / queue depth"| queue
    scheduler <-->|"Promote due jobs + create outbox intents"| db
    recovery <-->|"Recheck expired leases / schedule retry or fail"| db
    db -->|"Outstanding outbox intents"| publisher
    publisher -->|"Persistent prompts / routing + publisher confirms"| queue
    publisher -->|"Mark confirmed intents published"| db
    worker <-->|"Pull when idle / acknowledge delivery"| queue
    worker <-->|"Claim, lease, attempts, results, progress, presence"| db
```

- **API and durable acceptance:** PostgreSQL owns job lifecycle state. Immediate
  submission commits the job and its outbox intent together; future submission
  commits a scheduled job. API submission does not contact RabbitMQ. Workload
  bursts atomically commit all jobs, publication intents and a durable receipt.
- **Idempotency:** A unique-key insert arbitrates concurrent keyed submissions.
  A fresh read compares original input using JSONB equality and the UTC-normalized
  original schedule; mutable eligibility time is never treated as original input.
- **Maintenance:** One process supervises three independent tasks. Expected
  dependency outages retry; unexpected task failures fail the role visibly.
  Broker outages do not block DB-only scheduling or recovery.
  - **Due scheduler:** Locks up to 20 due jobs with `SKIP LOCKED`, rechecks DB wall
    time after locking, and atomically promotes eligible jobs to pending with an
    outbox intent. Initial schedules and automatic retry backoff share this path.
  - **Outbox publisher:** Orders outstanding intents by priority, creation time
    and ID. Sends persistent mandatory prompts to RabbitMQ and marks intents
    published only after positive routing/confirmation. Uncertain sends or marks
    can produce duplicate prompts.
  - **Expired-claim recovery:** Scans expired claims every five seconds by default.
    Each transition locks the job and rechecks its token and DB expiry, records
    `lease_expired` in matching attempt history, and schedules backoff or marks
    exhaustion. Attempts stay charged. Recovery creates no immediate intent;
    the scheduler later promotes eligible retries.
- **Execution workers:** Each worker pulls with `basic.get` only while idle, then
  locks the job to claim it and insert an attempt in one transaction. It
  acknowledges before executing the mock action; acknowledgement failure does not
  erase valid DB ownership. Stale or duplicate prompts cannot authorize execution.
- **Ownership and outcomes:** Renewals, completion and uncertain-write
  reconciliation lock the same job row and check ownership against DB wall time
  sampled after locking. Completion saves job and attempt outcomes together.
  Conservative local monotonic deadlines bound work; uncertain renewal pauses
  execution until fresh locked ownership confirmation.
- **Job types and progress:** Email, webhook, report and batch jobs support
  immediate and future schedules. Batch workers persist completed-prefix
  checkpoints; automatic retry resumes progress and manual retry resets it.
- **Dashboard and diagnostics:** The dashboard uses HTTP job controls and health
  SSE. Workers report presence independently of leases. A read-only diagnostic
  subprocess observes PostgreSQL and RabbitMQ for `/health`; presence and health
  observations do not authorize execution or repair work.
- **API validation:** Invalid fields, types, JSON, keys and UUIDs use the agreed
  `422 validation_error` envelope. Strings must be valid Unicode without NUL for
  PostgreSQL JSONB storage. Missing jobs return `404 job_not_found`.

## Known limitations

- **Mock actions:** Email, webhook, report and batch actions simulate work;
  webhooks make no outbound HTTP calls and reports generate no files.
- **External effects:** No exactly-once guarantee. An action may repeat after a
  crash, including a batch item whose checkpoint did not commit.
- **Delivery repair:** Outstanding outbox intents are retried, but there is no
  repair for a lost prompt after its intent has been marked published while the
  job remains pending.
- **Availability and ordering:** No HA, multiple-maintenance-instance support,
  dead-letter queue (DLQ), or fairness/aging guarantee. Priority does not guarantee
  strict execution or completion ordering across workers and redelivery paths.
- **Input and listing bounds:** No general request-body or additional string-length
  ceiling. Offset depth and payload bytes have no performance policy; concurrent
  inserts and state changes can shift later listing pages.
- **Retention:** Job history, idempotency bindings, workload receipts and stale
  worker identity rows have no cleanup policy and can grow indefinitely.
- **Runtime cancellation:** Async cancellation is cooperative; it cannot stop
  blocking CPU code or undo issued effects. There is no per-job timeout override
  or lifetime deadline across retries.
- **Diagnostics and access:** Health is an observation, not a maintenance-progress
  guarantee or production throughput promise. Logs go to stderr without durable
  audit storage or a retrieval API. The local reviewer dashboard has no
  authentication.

See [system design](docs/system-design.md), [assignment plan](docs/assignment-plan.md),
[roadmap](docs/specs/README.md), [decisions](DECISIONS.md) and [AI usage](AI_USAGE.md).

## Reports and resumable batches

```sh
curl -s http://localhost:8000/jobs -H 'Content-Type: application/json' \
  -d '{"type":"report","payload":{"report_type":"sales","parameters":{}}}'
curl -s http://localhost:8000/jobs -H 'Content-Type: application/json' \
  -d '{"type":"batch","payload":{"items":["A","B","C"]}}'
```

A report waits 3–5 seconds and returns only `result.file_url`, under
`https://example.com/mock-reports/`. This is a mock reference; no file is generated.
Report progress stays null. A batch accepts 1–10 opaque JSON values in stable order,
waits 0.2s per item, and commits each completed prefix before starting the next item.
GET and list derive `progress.completed_items`, `total_items` and two-decimal `percent`;
three items show 33.33%, 66.67% and 100%. Results stay null until completion, then
contain `{"total_items":3,"processed_items":3}`.

Automatic retry preserves checkpoints; manual retry with `expected_retry_cycle`
resets them. The last checkpoint and completion are separate transactions: 100%
can coexist with PROCESSING, SCHEDULED or FAILED. Another claim still costs an
attempt even if it only finalizes. Exhaustion never infers success. Cancellation
preserves the progress of waiting work. A crash between action and checkpoint may
repeat that item. Uncertain checkpoint writes pause progression and use a fresh
serialized same-owner read before retrying only the write; no exactly-once effect
is claimed.

The spec 05 harness includes a composed report and `[A,B,C]` demonstration: hold at
33.33%, kill the owned worker, recover, then observe attempt 2 begin at B. Public
Store inspection verifies `lease_expired` then `completed` history. Its process tests
also reproduce action/checkpoint-gap repetition, full-checkpoint exhaustion/reset,
wire COMMIT-loss/rollback, DB pause, and graceful/bounded batch drain. All gates and
fault controls live in test entry points; production has no test-control endpoint.

## Diagnostic health and logging

`GET /health/live` always returns `200 {"status":"alive"}` without dependency access.
Compose uses only this liveness endpoint as the API container probe. `GET /health`
returns the [exact diagnostic model](docs/design-questions/09-api-contract.md#health):
503 unavailable if either required dependency is down/unknown; otherwise 200 degraded
if statistics are missing or fresh idle+busy capacity is zero; otherwise 200 healthy.
Busy-only is healthy; draining-only is degraded. Failed jobs and backlog do not change
this policy. Diagnostic health never gates durable submission or repairs work.

Counts are independent read-only observations. Jobs reports all six statuses with
explicit zeroes; outbox counts unpublished intents; queue counts ready prompt copies,
including duplicates and excluding unacknowledged reservations. Unknown statistics
are null with a reason. Workers report fresh idle/busy/draining counts, with freshness
strictly age < configured staleness according to DB wall time. Presence is reported
capacity, not handler progress or permission to execute. One process UUID survives
reconnects; restart creates another. Started time and attempt references are retained.
There is no registry/history deletion policy; retained data can grow indefinitely.

Each API process shares one active collection, without a historical cache. A disposable
probe subprocess owns all DB/broker connections and emits completed sections as they
arrive. HTTP waits at most five seconds for collection (plus event-loop/network
scheduling); unfinished sections retain null/unknown and `probe_timeout`. At deadline
the child is killed and reaped, closing its sockets without waiting for driver cancel.
The slot stays occupied until reaping; callers arriving during cleanup return promptly
with unknown sections and `probe_cleanup`. Database connections are read-only with
1s SQL/lock limits and 2s connection timeout. Broker connection/passive inspection
has a 2s budget, queue inspection 1s, close 1s, all within the parent deadline.
A missing queue is `queue_missing` and is never created by health. Other section
reasons are `probe_timeout`, `probe_failed` or `database_unavailable` for
DB-dependent statistics that could not run. Top-level reasons are
`database_unavailable`, `broker_unavailable`, `workers_unavailable`, `no_active_workers`,
`job_counts_unavailable`, `queue_depth_unavailable`, `outbox_count_unavailable`.

The process isolation costs an interpreter startup and short-lived connections per
collection; it avoids dependence on Psycopg's potentially ten-second cancellation
cleanup. It is intended for modest diagnostic polling, with no throughput/HA promise.
Presence uses a separate repeatable autocommit statement and closes its private socket
before cancelling a timed-out query; reporting cannot extend drain with a server-cancel
handshake. Presence failures do not change leases, charge attempts or authorize work.

QueueKit application logs across roles are one JSON object per line: UTC timestamp,
severity, role, event and available job/worker/attempt-token context. Payloads, raw
request bodies, credentials and idempotency keys are excluded. Unexpected faults keep
exception type and stack locations, omitting exception text, source lines and locals.
Uvicorn access/server output, third-party client diagnostics and Docker service output
are separate, unnormalized streams; application JSON is identifiable by its object
shape and role. Job-associated events additionally use the `JobLog` model:
`job_id`, `level` (`info`/`warning`/`error`), `message`, `metadata` and UTC `timestamp`.
Messages retain the existing stable event names; metadata contains allowlisted
role/module and diagnostic context. Existing top-level severity/event/context
fields remain for compatibility. Events without an associated job remain ordinary
operational records. Logs go only to stderr; no log table, persistence pipeline or
log retrieval API is planned or implemented. Logging remains best-effort diagnostic
output, without audit-log durability or a maintenance-progress guarantee.

The complete harness adds health/mode/stale/crash checks, dependency outage diagnostics,
retained-volume restart and three-role JSON checks to all earlier journeys. Test-only
wire stalls verify repeated concurrent calls finish below a six-second test tolerance,
share one probe connection and release it before healthy recovery. These are finite
local checks, not a production latency or resource-capacity guarantee.

Presence ordering also covers uncertain server completion: confirm a DB wall-time
sample before sending the UPSERT, then update only if that sample is newer than
the stored last_seen_at. Closing a socket alone does not prove server rollback.
This prevents a delayed busy report from replacing a newer idle/draining report
without a new column or migration. The extra read costs one round trip. As with
leases/freshness, this assumes a reasonably synchronized DB wall clock; clock
correction is not a separate operational feature in this assignment.

The complete gate also runs `scripts/check-cleanup.py` against a uniquely tagged
copy of its built image: create a live one-off, raise a controlled verifier failure,
then use the same cleanup function and independently confirm container/volume/network/
image removal. Cleanup explicitly includes owned one-offs that Compose down can miss
when an attached verifier is interrupted. Only exact random project labels are used.

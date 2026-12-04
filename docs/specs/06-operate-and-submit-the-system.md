# Spec 06 — Operate and submit the system

Status: implemented and verified on 2026-12-03. The user requested implementation
and explicitly approved D1–D6 and expanded real-service seams/controls. Final source
`0de6aa1`; the complete fresh owned gate exited 0. Draft-only wording/proposals below
are historical and superseded by that authorization and the implementation resolution.

## Outcome and baseline

A fresh checkout starts reproducibly, runs all four mock job types, exposes honest
bounded diagnostic health, and provides reproducible submission evidence. Operators
can distinguish API liveness, dependency availability, reported worker capacity,
logical work and transport backlog through HTTP and contextual JSON logs.

Authoritative sources:

- [Assignment requirements and resume](../assignment-plan.md), [system design](../system-design.md),
  [decision summary](../../DECISIONS.md) and [open questions](../open-design-questions.md).
- [Exact health response and policy](../design-questions/09-api-contract.md#health),
  [presence/statistics agreements](../design-questions/02-worker-crash-recovery.md#discussion-worker-coordination-presence-and-statistics),
  [health rationale](../design-questions/02-worker-crash-recovery.md#agreement-health-and-statistics-response),
  [accepted schema](../design-questions/08-database-schema.md#s11-agreement-four-table-layout-and-attempt-constraints).
- [Spec 05 completion](05-execute-reports-and-resumable-batches.md#completion-evidence-and-limitations):
  implementation commit `5716414`, evidence commit `8589d7a`; recorded 113 passing
  tests, Ruff, query plans, spec 01–05 Compose journeys and independently verified
  owned cleanup. These are historical results, not checks rerun for this draft.

At the draft baseline, code registered each process identity with INSERT ON CONFLICT DO NOTHING;
repeated registration probes DB availability but does not refresh presence. Attempts
reference retained worker rows. GET /health/live existed; GET /health did not.
The shared formatter emits level/module/message JSON for worker/maintenance, with
context embedded in strings; API logging needs consistent configuration. Existing
Broker entry declares the queue and must not be reused unchanged for a read-only
probe. Existing persistence cancellation cleanup can exceed its operation timeout;
the health deadline must account for that explicitly.

## Scope and exclusions

Complete worker presence, diagnostic health, contextual JSON logging across roles,
fresh startup/restart verification, integrated regression evidence and required
README/DECISIONS/AI_USAGE reconciliation. Reuse existing modules and four tables;
no new service, dependency, endpoint beyond agreed /health, or migration is expected.

No frontend, metrics platform, readiness endpoint, central worker manager, provider
integration, production test switches, maintenance-progress monitoring, HA, throughput
SLO, DLQ, aging or post-publication PENDING repair. General body/string ceilings,
retention/deletion policy and history APIs remain deferred. Health is diagnostic,
not admission control or proof that handlers/maintenance are making progress.

## Acceptance criteria

1. **Presence identity and freshness.** Use one UUID per worker process start,
   unchanged across reconnects. Preserve started_at; refresh last_seen_at with DB
   wall time every configured presence interval (default 10s), including while idle
   and during long handlers. Report idle/busy/draining and optional current_job_id.
   Fresh means DB age strictly less than configured staleness (default 30s);
   equality is stale. Registry data never authorizes execution or replaces leases.
2. **Mode and shutdown.** Publish busy/current job after confirmed claim and idle
   after local attempt supervision ends. Once stop is observed, report draining
   through bounded drain and never return to idle or receive new work. A process
   restart gets a new identity. Crashed rows age out of counts; stale rows and
   attempt history remain intact. Best-effort final reporting cannot extend drain.
3. **Presence failure isolation.** Expected DB failures retry with bounded waits;
   an uncertain presence write may be safely repeated. A failed presence write
   neither charges an attempt nor changes ownership. Existing DB-outage receive
   pause and conditional renewal/resume rules remain intact. Unexpected supervised
   presence-task failure fails the role visibly rather than silently losing reporting.
4. **Exact HTTP contract.** /health returns the agreed status, checked_at, reasons,
   dependencies, workers, jobs, queue and outbox models; diagnostic 503 retains
   that model rather than the generic error envelope. /health/live remains 200
   {"status":"alive"} without DB/broker operations, including during outages.
5. **Honest statistics.** Jobs includes all six statuses with explicit zeroes when
   successfully counted. Fresh workers reports idle/busy/draining counts. Outbox
   counts unpublished intents. Queue ready_messages counts selectable prompt copies,
   including duplicates and excluding reserved/unacknowledged messages. Failed or
   unsupported collection is null with a reason, never a manufactured zero or
   partial total. Counts are independent bounded observations, not one global snapshot.
6. **Status precedence.** Required DB or broker down/unknown yields 503 unavailable.
   Otherwise missing statistics or zero fresh idle+busy workers yields 200 degraded;
   otherwise 200 healthy. Busy-only capacity is healthy; draining-only is degraded.
   Failed mock jobs, nonzero backlog or a broker outage do not independently reject
   a durable DB/outbox submission. Health does not mutate queues/jobs or run repairs.
7. **Bounded probes.** Concurrent requests, unreachable dependencies, stalled SQL,
   missing queue and broker disconnect finish within the documented response bound.
   No unbounded reconnect, abandoned growing task set or permanently occupied probe
   capacity. Successful connectivity and failed statistics remain distinguishable.
8. **Contextual logs.** Application events across API/worker/maintenance are valid
   single-line JSON with UTC timestamp, severity, role, event and available job/
   worker/attempt context as fields. Record key claim/outcome/recovery/publication,
   outage/reconnect and shutdown events. Preserve exception diagnostics safely;
   do not log credentials, payloads, raw request bodies or idempotency keys.
   Third-party/server output must be documented separately if not normalized.
9. **Reproducible delivery.** An owned fresh Compose project builds from the lock,
   applies migrations twice safely, starts all roles, demonstrates health and all
   four types, survives retained-volume restart, and passes the full prior suite.
   Keep liveness as the API container probe; diagnostic degradation must not cause
   dependency-driven API restart. Record cleanup on success and failure.
10. **Submission closure.** README commands/examples/configuration match delivered
    behavior. DECISIONS covers required trade-offs; AI_USAGE records actual help,
    corrections and limits. Map requirements to executed evidence and deferred gaps.
    Record final source revision, commands/results and review scope; do not infer
    completion from a test count or rewrite historical evidence as a fresh run.

## Proposed implementation decisions

### D1 — Presence reporting and supervision

Recommend a single supervised periodic presence writer per process, with immediate
startup/mode-change reports and an immutable mode/job snapshot per write. Serialize
reports so a delayed busy write cannot overwrite draining/idle; preserve started_at
on safe upsert. Keep ownership renewal separate with operation-scoped connections.
Add validated presence_interval=10s and presence_stale_seconds=30s settings, requiring
interval < staleness. DB congestion may still make a live process appear stale.

Alternative: refresh only on receives/lease renewal. It saves a task but misses idle,
long action and drain reporting. Do not make presence success an ownership predicate;
retain existing pre-receive DB availability check until a safe equivalent is proven.

### D2 — Bounded health collection

Recommend independent DB/broker connectivity probes followed by independently
bounded stats, under a 5s overall collection deadline. Use short-lived read-only DB
queries with server statement/lock limits and a dedicated broker connection with
passive queue inspection; never declare/create a missing queue. Do not route through
Broker.__aenter__ unchanged. Connectivity up can coexist with unknown statistics.
Timeout/indeterminate connectivity is unknown; confirmed refusal/disconnection is
down. A missing queue after successful connection means unknown queue statistics
and degraded health, without creating it.

Before implementation, verify cancellation/close behavior with the pinned clients.
Recommend one active collection per API process, concurrent callers sharing it;
no historical result cache. At the deadline return the completed sections and null
reasons for unfinished sections; bound cleanup separately without allowing repeated
calls to accumulate cleanup tasks. While cleanup occupies the slot, return unknown
sections promptly. Validate this design against the existing Psycopg cancellation
allowance; a nominal asyncio timeout alone does not satisfy criterion 7.
Alternative: reuse ordinary 5s operations sequentially; simpler but multiplies latency
and may violate bounded response. Exact env names and cleanup cap must be recorded
with measured evidence; no new numerical performance claim beyond this proposal.

### D3 — Count semantics and reason vocabulary

Recommend separate Store diagnostic read operations for connectivity, worker
freshness, job counts and outstanding intents; use DB time for freshness. Retain
existing indexes pending representative plans. Use broker passive ready depth for
the one configured queue; verify reservation exclusion against the real broker.
No management API dependency or per-priority totals. Adopt stable reason codes
(e.g. database_unavailable, broker_unavailable, workers_unavailable,
no_active_workers, job_counts_unavailable, queue_depth_unavailable,
outbox_count_unavailable), documenting timeout/unsupported distinctions in section
reasons. Freeze the exact vocabulary in the API topic during acceptance.

The older health rationale mentions a worker total whereas the exact API model has
only fresh mode counts. Recommend following that exact model and deriving any total
client-side; surface this discrepancy during review rather than adding a field.

### D4 — Worker retention

Recommend no deletion/cleanup in this milestone. Filter stale rows at read time,
preserve restrictive attempt-worker FKs, and document unbounded registry growth.
An initially small registry can use the accepted scan; revisit an index with evidence.
Alternative: delete stale rows, which conflicts with history references and needs
an explicit retention/FK policy. Health staleness is not permission to delete history.

### D5 — Shared structured logging

Recommend a small shared logging setup and explicit event context fields, configured
for every role including API startup. Context travels with each event or scoped
context; avoid global mutable job context that leaks across concurrent requests.
Retain safe exception type/trace data, emit one JSON line, and document server-log
handling. No generic telemetry framework, audit log guarantee or payload capture.
Alternative: parse existing message strings; brittle and hard to query reliably.

### D6 — Final delivery gate

Recommend scripts/check-spec06.py following existing owned-resource harnesses,
running the full suite, pinned Ruff, representative query plans, prior composed
journeys and new health/presence/restart journeys. No CI provider is required;
document the same command for CI use if one is later added. Review implementation
against criteria and architecture, then reconcile docs and record commit/evidence.
Do not broaden into deferred operational features to make health appear stronger.

## Proposed behavioral test seams — confirmation required

- **HTTP with real processes, PostgreSQL and RabbitMQ:** verify exact health schema,
  status matrix, count semantics, idle/busy/draining/stale transitions, dependency
  outages/restoration, liveness independence and broker-down durable submission.
  Catches role integration; cannot force every DB boundary deterministically.
- **Public Store/PostgreSQL operations:** use existing real-server lock/fault controls
  for freshness boundary, safe repeated reports, history retention and partial stats
  failure. Observe through public diagnostic reads, not arbitrary internal queries.
  Catches DB rules; does not establish process reporting or broker behavior.
- **Public broker diagnostics with real RabbitMQ:** preload known prompts, reserve
  one, verify ready depth, duplicates, missing queue without recreation and reconnect.
  Catches actual transport semantics; does not imply logical job totals.
- **Real process output and owned Compose lifecycle:** parse application JSON logs
  for representative job/attempt context, safe errors and cross-request isolation;
  test blocked probes and bounded response/cleanup under repeated concurrent calls,
  then retained-volume restart and complete regression journeys. This verifies
  observable output and resource bounds, not internal formatter/collaborator calls.

Reuse existing deterministic handlers, owned process controls and test-only item
gates. Propose shortened validated presence intervals and real DB lock/wire stalls
for boundary tests; no production fault endpoint. Inject only time/external fault
boundaries where unavoidable. New health-specific concurrency/stall controls need
explicit confirmation. Use bounded polling, fixed isolated datasets and tolerances
that separate response deadline from cleanup. Run locally in the locked image
against real services; no network research or dependency upgrades are required by
this draft. Finite tests cannot prove every interleaving or production scale.

## Implementation sequence after authorization

1. Resolve D1 first, then remaining proposals and confirm expanded seams. Finalize
   exact deadline/cleanup settings and reason vocabulary without changing policy.
2. Add one failing public presence behavior, implement reporting/supervision, then
   incrementally cover modes, failures, freshness and retained history.
3. Add diagnostic reads and broker passive probe through failing public tests;
   expose /health and complete status/partial-failure/deadline journeys.
4. Complete structured logs across roles and verify observable context/safety.
5. Extend the owned harness, restart/delivery demos and query plans. Run final
   checks, review scope, reconcile submission docs and record evidence/limitations.

## Reproducible demonstration to deliver

Start an empty owned project; show /health/live alive and /health healthy with fresh
idle capacity. Submit each mock type and retrieve results. Hold a batch in a test
entry point to show busy-only healthy, then signal drain and show draining capacity.
Kill an owned worker and show its row excluded after staleness; restart with a new
identity and recover healthy capacity. Stop broker: show diagnostic 503, live 200
and durable keyed submission; restore broker and observe completion. Stop DB: show
bounded diagnostic 503 and live 200; restore and verify recovery. Reserve a known
prompt to show ready count excludes it. Restart with retained volumes, verify prior
jobs/key binding, then independently confirm removal of only owned resources.

## Completion evidence and limitations

Final source: `0de6aa15715e3655161f9bd8c2d7f3f5b6ba55a5` on `impl/spec-6`.
Review scope: every changed/new file since baseline `6ed403b`, including runtime,
configuration, harnesses, tests and submission docs (32 files at the source revision).
The following closure commit changes documentation only.

Executed from the repository root:

```sh
python3 scripts/check-spec06.py
```

Exit **0**, fresh project **queuekit-spec06-89d6e4908a42**:

- **126 tests passed in 300.74s** against real PostgreSQL/RabbitMQ and separate roles.
- Pinned Ruff lint passed; image format check passed (52 Python files).
- Locked image build, empty owned volumes, migration replay twice and real startup passed.
- Representative listing and diagnostic job/fresh-worker/unpublished-intent plans
  ran over 2,000-row fixtures; owned plan database cleanup passed. Existing indexes
  were retained; this establishes no production-scale latency guarantee.
- All spec 01–05 Compose journeys passed: completion/idempotency, scheduling,
  deterministic failure/retry/exhaustion/reset, listing/cancellation/priority,
  dependency interruption/recovery, report results and resumable batch death/recovery.
- Spec 06 passed idle/busy/draining/stale/replacement capacity, current production
  worker claim/outcome logs, contextual events across all three roles and retained-
  volume restart preserving the result and idempotency binding. Restart rediscovers
  Docker's ephemeral host API port.
- Broker-down durable acceptance/restored completion and diagnostic 503, DB-down
  bounded diagnostic 503, independent live 200, safe persistence errors and migration-
  failure startup gating passed. Liveness remains the API container probe.
- `check-cleanup.py` passed a controlled verifier failure with a live owned one-off,
  then independently confirmed container/volume/network/unique-image removal. The
  final main project also independently confirmed all four inventories absent.

A separate final-runtime operational demo passed modes, strict three-role log checks,
retained restart and independent development-project cleanup. The shared development
image tag was retained; all owned incremental project resources and earlier unique
verification images were reconciled. A final aggregate inventory confirmed all six
owned incremental/final projects and their unique verification images absent.
Earlier failing/interrupted snapshots are
recorded in AI_USAGE and are **not** substituted for the successful final gate.

| Criterion | Executed evidence and review |
| --- | --- |
| 1 — identity/freshness | Public Store mode/repeat/stale tests and process periodic-report tests; UUID/start-time preservation and strict DB predicate reviewed; replacement capacity demonstrated. |
| 2 — mode/shutdown | Held-action busy/drain and idle-exit process checks, earlier bounded drain regressions, kill/stale/replacement Compose journey, retained history. |
| 3 — failure isolation | Real blocked row and late-server-write advisory-lock tests, retry after failure, visible unexpected reporter exit and prior DB-outage ownership regressions. |
| 4 — exact HTTP | Real API exact-model/zero-count test plus composed unavailable/liveness checks; diagnostic 503 retains the model. |
| 5 — honest counts | Duplicate/reserved RabbitMQ prompt checks, successful explicit zeroes and independent table-lock stats failure; reviewed all-six-status and unpublished-intent SQL. |
| 6 — precedence | Busy-only healthy/draining-only degraded HTTP checks, missing queue degraded, dependency outages unavailable, broker-independent durable submission and restored delivery. Failed jobs remain in the completed regression dataset without independently degrading health. |
| 7 — bounded collection | Two batches of eight stalled authenticated SQL requests, one shared probe connection per batch, HTTP under 6s test tolerance, socket closure within 2s further tolerance, then recovery; concurrent healthy calls, missing queue and composed outages. |
| 8 — contextual logs | Gated and actual python-module worker output tests, payload/key absence, safe failure type/trace, and composed API/worker/maintenance job/publication/claim/outcome fields. Explicit per-event context reviewed for isolation. |
| 9 — reproducibility | Complete fresh locked-image gate, all prior journeys, retained-volume restart, liveness-only container probe and success/failure owned cleanup. |
| 10 — closure | README/config/examples, DECISIONS, AI_USAGE, test coverage and design/resume/register reconciliation; this source/command/result/review record. |

Review fixed late uncertain reports overwriting newer modes, cancellation cleanup,
idle shutdown reporting, concurrent collection response ownership, python-module
logger names, ephemeral restart port discovery and interrupted one-off cleanup.
No material finding remains within this milestone's agreed scope. No runtime or
harness file changed after the successful final source snapshot.

Finite checks do not prove every interleaving, OS scheduling or production scale.
Timed freshness checks use margins; equality is enforced by the reviewed strict SQL
predicate rather than a test synchronized to a DB microsecond. Reports may be stale;
counts are independent observations; DB wall-clock correction is not separately
handled. Probe subprocesses cost startup/connections. Registry/history growth,
single-node dependencies, no maintenance-progress proof, no exactly-once external
effects, deferred PENDING prompt-loss repair, DLQ and aging remain explicit limits.

## Implementation resolution — 2026-12-03

D1–D6 are accepted as the baseline. Presence is one serialized supervised writer,
with immediate event wakeups on mode changes and periodic reports. Independent
ownership renewal and pre-receive registration/availability checks remain unchanged.
A repeatable autocommit UPSERT preserves started_at, uses DB wall time and updates
mode/current job. It owns a private socket closed before cancellation, preventing
report cleanup from adding the driver's cancel handshake to drain. Unexpected
reporting failure terminates the role visibly. Stale rows/history are retained.

Health follows the exact fresh mode-count model, without an extra worker total;
this resolves the older prose discrepancy. Stable reasons and configuration are
listed in README and the API topic. No migrations or dependencies were added.

D2 implementation refinement: use a single disposable probe subprocess per API
process, rather than in-process driver cancellation. This provides hard socket
isolation: kill/reap at the five-second collection deadline; completed sections are
retained and concurrent callers share the same collection. No historical cache or
reconnect is used. Reaping holds the slot; new callers during cleanup promptly get
unknown sections with probe_cleanup. There is no driver cleanup task set. OS child
reaping is not assigned an invented portable latency guarantee; repeated real wire
stall tests verify closure within a two-second test tolerance and HTTP under six
seconds including scheduling. DB reads use 1s statement/lock and 2s connect limits;
broker 2s connection/inspection envelope, 1s passive query and 1s close allowance.
The trade-off is interpreter startup and transient connections per collection.

QueueKit logs carry explicit event context fields; exception types and stack
locations are retained without exception messages/source/locals. API logging is
configured at lifespan startup. Uvicorn/third-party/service output remains separately
documented. Prior tests that asserted free-text exception messages now assert
structured role_failed/error_type events while retaining lifecycle checks.

Verification seams are the approved HTTP/process, Store/PostgreSQL, RabbitMQ and
real process-output interfaces. New test-only faults lose actual authenticated SQL
replies or lock the real table/worker row. No production fault endpoint is added.

Presence ordering also covers uncertain server completion: confirm a DB wall-time
sample before sending the UPSERT, then update only if that sample is newer than
the stored last_seen_at. Closing a socket alone does not prove server rollback.
This prevents a delayed busy report from replacing a newer idle/draining report
without a new column or migration. The extra read costs one round trip. As with
leases/freshness, this assumes a reasonably synchronized DB wall clock; clock
correction is not a separate operational feature in this assignment.

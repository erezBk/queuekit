# Behavioral verification

Dashboard extension seams were confirmed on 2026-12-04. The complete current
backend gate is `python scripts/check-spec06.py`; it includes real HTTP burst
creation/replay/conflict/validation and repeated health SSE observations.
The verified run passed 128 tests plus the existing composed delivery journeys.
Browser journeys live in `client/e2e/dashboard.spec.ts`; from `client/`, run
`npm run test:e2e` against a running disposable backend/dashboard, or set
`DASHBOARD_URL` for a containerized dashboard. These create a few real mock jobs.
They cover submit/inspect/cancel, configurable polling, workload bursts, SSE and
phone-width overflow. See [client evidence](../docs/design-questions/10-client-app.md#verification-evidence--2026-12-04)
for executed results and coverage limits.

Spec 01's seams and spec 02's additional operations, D1–D6 and deterministic
worker startup controls were explicitly accepted on 2026-12-03. Run all checks on fresh owned resources:

```sh
python3 scripts/check-spec03.py
```

Host dependencies: Python 3.11+ and Docker/Compose. The command builds the locked
non-root image, applies migrations twice, runs pytest against real PostgreSQL and
RabbitMQ, checks Ruff, and starts the actual Compose API/worker/maintenance roles.
It demonstrates broker stop/reconnect, DB outage/liveness and migration-failure
gating, then deletes only that random project's volumes and image. It uses a
separate test database from the demonstration; ordinary development storage is
never a cleanup target. No internal mocks or in-memory dependencies are used.

| Checks | Seam and evidence | Principal gaps |
| --- | --- | --- |
| Submission/retrieval/validation | Separate real API process over HTTP; full Job, defaults, nullable fields, invalid JSON/fields/types/key/UUID, original schedule normalization and temporary scope | No load/body-size or frontend claims |
| Idempotency | HTTP and real DB concurrent same/mixed-key requests, keyless independence, completed replay and conflict | No key cleanup/reuse policy |
| Atomic persistence | Production Store operations; job/intent rollback, one claim/attempt under contention, rejected/rolled-back claims, ordered full outbox candidates before limit | Recovery remains spec 04 |
| Ownership | Wrong/expired token renewal/completion rejection; post-lock DB wall-clock sampling; nonpending/missing classification; pending ignores mutable available_at | No expired-lease recovery implementation |
| Commit ambiguity | Real wire proxy forwards COMMIT then drops caller connection, while deferred trigger blocks original server transaction; fresh Store reconciliation waits, recognizes outcome and does not duplicate job/attempt/result | Does not model all OS/network partition modes or prove exactly-once external effects |
| Completion | Separate API, worker, publisher processes with real DB/broker and normal 1–3s mock action | Mock actions only |
| Transport | Production Broker with real quorum queue; mandatory return is not positive confirmation; unresolved delivery survives close and is redelivered | No broker HA or exhaustive nack/timeout fault matrix |
| Interruption | Real worker subprocess; next prompt remains broker-selectable; short lease renews during drain; short drain and blocked renewal leave processing without false success | Broader outage/recovery scenarios belong to spec 04 |
| Deployment/outages | Fresh image without mounts; safe repeat migration; all three Compose roles; broker-independent submission/reconnect; both dependencies stopped while liveness works; failed migration blocks API startup | No full diagnostic health, worker presence or performance claims |

Fault setup uses raw DB/broker operations solely to establish timing, constraints,
state or connection faults. Assertions read the chosen production interfaces; HTTP
checks do not inspect hidden SQL fields. Store.inspect is the persistence diagnostic
contract for durable attempts/intents and is not exposed as an HTTP endpoint.
The production operation interface/defaults are documented in spec 01.

Tests create permanent job/worker history within disposable storage and temporary
queues. They must not run against valuable application data. For an already
migrated disposable project, use:

```sh
docker compose -p DISPOSABLE_PROJECT run --rm --no-deps -T app \
  python -m pytest -q -p no:cacheprovider
```

The six required assignment test areas remain: submission/retrieval, completion,
failure/retry, cancellation, idempotency and priority. Specs 01–02 cover submission, completion, failure/retry and idempotency, with
safety checks; spec 03 adds cancellation and the full priority demonstration. Ordering
of outbox candidates here does not close the full spec 03 priority demonstration.
Spec 00 probes in scripts/ verify environment compatibility/restart persistence,
not application lifecycle behavior. No CI platform was introduced.

## Spec 02 verification

- Store: future email/webhook boundaries, concurrent promotions, intent rollback;
  exact persisted 30s/60s delays, three-claim budget, history/summary preservation,
  expired/wrong/repeated owner rejection, missing/mismatched-attempt rollback,
  guarded concurrent/stale cycles, batch checkpoint reset and legacy deadline overflow.
- Wire faults: committed and rolled-back COMMIT reply loss for failure, promotion
  and manual retry. Lock barriers preserve serialization; reconciliation recognizes
  historical failure even after manual retry. Scheduler rescans cannot duplicate intent.
- HTTP/real processes: scheduled completion, injected fail-once and exhausted
  webhooks, manual cycle success, immutable key replay, strict command validation,
  safe DB-unavailable guidance, renewable failure drain and bounded cancellation.
- Composed demo: restart maintenance while broker is stopped, observe durable due
  promotion and accept manual retry, restore broker and observe completion. Uses
  base 1s/poll 0.1s; default-delay assertions run separately with base 30s.

`tests/controlled_worker.py` is a test-only entry point. It injects a set of failed
(ID, cycle, committed attempt) tuples at startup. There are no payload switches,
API controls or production outcome environment variables. Both production and test
webhooks retain 1–2s sleeps and perform no outbound HTTP. Statistical assertions
are intentionally absent. Fault coverage is finite; recovery and the full outage
matrix remain spec 04. The original check-spec01 command still runs regressions
and its baseline demonstrations; check-spec02 adds the composed retry journeys.


## Spec 03 verification

D1–D5 and the new seams/controls were explicitly confirmed before tests were written.
`test_controls.py` covers full default/filtered/tied/last/empty pages, pagination and
unknown/repeated/invalid query keys; pending/scheduled cancellation, strict no-body
commands, key replay/conflict and ineligible states; concurrent cancels; unchanged
retry summary/checkpoint/history; forced claim/cancel and scheduler/cancel winners;
post-lock wall-time sampling; no promotion of cancelled initial/automatic retry
waits; and committed/rolled-back actual COMMIT reply loss through public HTTP.
A read during the original blocked commit is deliberately shown not to prove rollback.

`test_control_transport.py` separately preloads a fresh confirmed mixed-priority
quorum queue and observes 3,2,1 through sequential Broker receive/ack operations.
`gated_worker.py` gates only mock action completion over test-local TCP. Production
receive/claim/heartbeat/watchdog/finalization execute normally. Observed gate IDs
and broker ready counts prove non-preemption, no private waiting buffer, A/C/B
execution and retirement of both prepublished and late cancelled prompts.
Native returned-priority behavior is intentionally not constrained by these tests.

`conftest.py` gives listing/race scenarios their own entire database population,
creates/migrates it and drops only that owned database, even on failure. External
row locks, deferred triggers and pg_blocking_pids establish transaction barriers;
no sleep alone is used to choose a race winner. Outbox fixtures independently test
priority, age and stable intent-ID ties before a small selection limit.
`list_query_plans.py` separately owns/cleans its representative plan database.
`check-spec03.py` adds query-plan output and composed listing/cancel/broker-outage
journeys to all spec 01/02 checks; full priority evidence stays in the controlled
Broker/process scenarios. Fault coverage is finite; recovery remains spec 04.

## Spec 04 verification

The direct implementation request authorizes the spec’s additional controls.
`test_recovery.py` exercises production Store recovery against PostgreSQL: exact
history/backoff, charged-budget exhaustion, repeated/concurrent calls, stale tokens,
old-owner write rejection, invariant rollback and actual row-lock barriers. The new
wire cases in `test_uncertainty.py` drop real renewal/recovery COMMIT replies while
the original transaction remains blocked, then confirm committed/rolled-back state
under a fresh lock before any retry. These are finite faults, not exhaustive partitions.

`test_recovery_process.py` uses real HTTP/worker/maintenance/DB/broker processes,
owned queues/databases and test-only action gates. It verifies acknowledged-claim
worker death, successful retry, repeated-death exhaustion/manual retry, long healthy
renewal, graceful/bound-exceeded drain, short/long DB interruption and visible
unexpected heartbeat/maintenance failure. The DB gate forwards real wire bytes;
production Store/Broker are never mocked. `faulty_worker.py` injects only an
unexpected heartbeat exception. Compose’s `file_gated_worker.py` gates only an action
inside its owned disposable container; no production payload/runtime switches.

`python3 scripts/check-spec04.py` includes all regressions, pinned Ruff, query plans
and Compose broker interruption/recovery journeys. It independently checks absence
of owned containers, volumes, networks and image after cleanup. No HA, throughput,
exactly-once external effects, exhaustive cancellation/partition race matrix or
native returned-message priority ordering is claimed.

Final evidence: `check-spec04.py`, project `queuekit-spec04-84aff117891f`, exited 0;
87 passed in 173.22s, Ruff, query plans, Compose and independent cleanup passed.

## Spec 05 verification

The user explicitly approved the expanded seams and controls before new tests.
Run `python3 scripts/check-spec05.py` for the complete earlier regression suite,
Ruff, query plans, composed report/batch demo and independently confirmed cleanup.

- HTTP/real roles: immediate and scheduled reports/batches, mixed opaque JSON values,
  one/ten-item bounds, validation before replay, order/content conflicts, current
  replay, intermediate GET/list progress and successful results.
- Public Store/PostgreSQL: expected one-step advancement, same-owner duplicate
  confirmation, bounds/type/invariant rejection, 33.33/66.67 rounding, incomplete
  completion rejection, summary derivation, expiry/recovery/renewal/completion
  serialization, cancelled prefixes, full-prefix budget exhaustion and manual reset.
- Real wire faults: original checkpoint COMMIT remains in flight after its reply
  is lost; locked reconciliation waits for commit or rollback. Later tokens/cycles
  cannot confirm the uncertain caller. The optional query selector keeps a single
  checkpoint fault separate from real heartbeat/claim traffic; its trigger is
  removed after the controlled transaction resolves.
- Real process gates: `batch_worker.py` reports job/cycle/attempt/item-index/phase,
  waits for bounded external release and acknowledges readiness before proceeding.
  Gates before action, after action and after checkpoint demonstrate actual death,
  possible repetition, skipped committed prefixes, finalization-only replacement,
  exhausted 100% progress/reset, live COMMIT-loss reconciliation without action
  replay, DB pause, renewable drain and bounded abandonment. Repeated values are
  distinguished by their positions. `file_batch_worker.py` supplies the disposable
  Compose counterpart; no controls are accepted through production endpoints/payloads.

Short settings in controlled process cases: lease 3s, heartbeat .3s, DB .5s,
margin .2s, retry/poll .1s, retry base .5s, drain 6s (or .5s for abandonment).
The composed partial-prefix demonstration uses lease 6s, heartbeat 1s, DB 1s,
margin .2s and retry .1s; production defaults stay unchanged. The default three-claim
budget remains separately checked; the exhausted final-prefix process scenario uses
an explicitly stored one-claim budget. Coverage is finite and makes no exactly-once,
provider-effect, exhaustive interleaving, HA or throughput claim.

## Spec 06 verification

Approved seams: real HTTP/roles, public Store/PostgreSQL, real RabbitMQ and process
output/lifecycle. `python3 scripts/check-spec06.py` runs all prior tests/journeys,
pinned Ruff, query plans and the new operational demonstration in an empty owned
Compose project, cleaning up independently on success/failure.

Presence tests cover safe mode replacement, idle/long-action/drain reports, stale
filtering without deletion, repeatable blocked writes with bounded socket-close
cleanup, and visible unexpected reporter failure. Health tests exercise exact model,
explicit zeroes, missing queue without creation, duplicate/reserved prompt semantics,
busy/draining policy and partial stats failure under a real table lock. A test-only
TCP proxy authenticates real DB clients then loses SELECT replies: two batches of
eight concurrent HTTP calls each share one probe connection, return within six
seconds, close it within two further seconds, then recover without restarting API.
Process logs prove UTC/role/event/job/worker/token context and absence of supplied
payload/key secrets. Compose adds outages, stale/killed capacity, retained-volume
restart, result/key persistence and three-role log parsing. Liveness alone is used
as the container probe.

These finite checks do not prove arbitrary OS scheduling latency, all partitions,
production scale/HA, handler or maintenance progress, exactly-once external effects,
or retained-history storage bounds. Final executed results belong to spec 06.

A real BEFORE INSERT advisory-lock gate separately holds an uncertain busy report
before it locks the worker row. A newer draining report commits first, then the old
statement is released: public worker counts must remain draining. This test failed
before DB-time ordering protection was added. Presence stores a confirmed DB sample
before issuing the write and rejects older samples on conflict.


Final spec 06 evidence: source `0de6aa1`, fresh project
`queuekit-spec06-89d6e4908a42`, `python3 scripts/check-spec06.py` exit 0;
126 tests passed in 300.74s, Ruff/format, listing+diagnostic plans, all composed
journeys, production role context, retained restart and independent success/failure
cleanup. See the [full acceptance map](../docs/specs/06-operate-and-submit-the-system.md#completion-evidence-and-limitations).

## JobLog output model verification — 2026-12-04

The existing production-module process-output test asserts job_id, info level,
stable event-name message, allowlisted metadata and UTC timestamp, alongside
legacy event/severity/context fields. Payload/key exclusion remains covered by
the other process-output scenario. No new test seam, persistence, migration or
business-state control was introduced. The new assertion failed before the model
was wired in, then passed against real PostgreSQL/RabbitMQ.

Full gate: `python3 scripts/check-spec06.py` exited 0 in isolated project
`queuekit-spec06-29e52ae4854b`: **128 passed in 310.03s**, Ruff lint and format
(56 Python files), representative query plans, all spec 01–06 Compose journeys,
three-role JSON logs, recovery/batches, retained-volume restart and independently
confirmed success/failure cleanup passed. The runtime/test source snapshot was
unchanged after this successful gate; subsequent edits only record evidence.
Targeted logging tests separately passed 2/2 in 12.05s after the deliberate red.
No frontend code changed; no frontend-specific checks were rerun.

## Two concurrent workers — 2026-12-04

`python3 scripts/check-gaps.py tests/test_recovery_process.py -k two_workers`
builds and cleans a new isolated Compose project. The test holds two actual worker
actions concurrently, accepts either arrival order, observes HTTP processing and
Store diagnostic distinct ownership, proves a third prompt is broker-selectable,
then releases all gates and checks one completed attempt per job. No new production
control or test seam. A deliberate single-worker control failed waiting for the
second arrival; two workers passed in 9.21s. Full isolated gate passed: 129 tests in 304.92s, Ruff, query plans, all Compose journeys/restart and independent cleanup (`queuekit-spec06-6eb58ed01819`, exit 0).


## Runtime timeout checks — verified 2026-12-04

`python3 scripts/check-gaps.py tests/test_timeouts.py` uses existing approved real
HTTP/process/Store/action/item/wire-fault seams. A held action outlives its renewable
lease but reaches a fixed runtime failure; normal backoff/exhaustion, below-limit
completion, saved-prefix resume, shorter drain and stale-owner rejection follow.
Real lost completion COMMIT replies (commit/rollback) remain reconcilable after the
execution deadline. DB pauses count toward the allowance but do not authorize
failure writes; uncertain checkpoint COMMIT at expiry preserves exactly the prefix
that commits. Invalid finite/positive configuration is rejected at role startup.
Targeted runs passed 8 checks in 58.22s and 3 in 27.27s, each independently cleaned.
Full changed-source gate passed: 140 tests in 403.71s, Ruff/query plans, all Compose
journeys/restart and independent cleanup (`queuekit-spec06-990e6d269994`, exit 0).
`timeouts_demo.py` adds a composed renewable
held-action timeout followed by successful retry using the existing file gate.
Finite interleavings only; no blocking CPU or exactly-once effect claim.

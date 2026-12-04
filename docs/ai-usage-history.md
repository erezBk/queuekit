# AI usage: chronological development record

Archived from the root AI_USAGE.md during submission preparation on 2026-12-04.
This is historical evidence, not the current feature/status summary. Statements
such as "in progress", "not implemented yet" and interim failures describe the
snapshot at that point in development. Later completion records supersede them.
See [AI_USAGE.md](../AI_USAGE.md) for the submission summary and
[assignment-plan.md](assignment-plan.md#resume-here) for current scope.

---

# AI Tool Usage

## Tools I Used

- Dashboard extension (2026-12-04): Codex built the Vue 3/TypeScript/Vite/Tailwind
  dashboard from the collaboratively refined mockup, added health SSE and atomic
  workload receipts, and used Context7 official framework documentation, npm,
  Docker, pytest and Playwright for implementation/verification. The user chose
  the stack, requested the UI behavior, and confirmed the new test seams.
  Browser checks exposed mobile overflow from an absolutely positioned accessible
  table label; containing it within the jobs panel fixed the actual failing check.
  An initial regression command ran older tests against an unmigrated shared DB;
  verification switched to the existing isolated full delivery harness. No load
  benchmark or production capacity claim is inferred from these checks.

- OpenAI Codex: read the assignment and local project skills, extracted requirements,
  and created the initial project scaffold and documentation placeholders.

## What Helped Most

Codex selected and locked compatible tooling from current official sources, built
the shared application image and Compose environment, and ran disposable real-service
probes, including priority and restart persistence in an isolated fresh project.

## What I Had to Fix

The initial smoke cleanup used `if-unused=True`, unsupported by quorum queues.
Real execution exposed it; cleanup now targets the unique run-owned queue without
that flag. An implicit Compose project-name mismatch was also corrected with an
explicit default name.

## What AI Struggled With

Initial version selection used Python 3.14 before confirming 3.15 client wheels.
The final compatibility check corrected the pin to Python 3.15.2 and reran all
smoke scenarios. Host Python certificate discovery and old uv caused setup friction;
verified system curl and a temporary pinned uv binary avoided host configuration changes.

## Spec 01 implementation

Codex read the spec, accepted design records and local delivery/TDD guidance. The
user explicitly accepted all remaining recommendations and behavioral seams and
authorized incremental delivery. Codex implemented direct-SQL migrations, the HTTP
adapter, shared persistence operations, outbox publisher, idle pull worker and
lease/uncertainty/drain handling. It added real-service HTTP/persistence/broker
checks and a fresh-project Compose demonstration with owned-resource cleanup.

The most useful checks were concurrent key/claim tests, actual lease expiry and
post-lock time sampling, and a PostgreSQL wire proxy/deferred-trigger barrier.
The latter exposed the important difference between a caller seeing an error and
the original transaction having finished. Tests verify through production interfaces.

Corrections during delivery: SQL rollback belongs in Yoyo's separate .rollback.sql
file; an early migrated-schema check exposed the mistaken inline rollback format.
The older spec 00 probe used the same format and was corrected to verify the table
exists after apply as well as absence after rollback. Fresh-image execution also
exposed the non-root Ruff cache path, fixed to /tmp. Host orchestration retains
Python 3.11 syntax despite the application Ruff target being Python 3.15.

Driver docs were checked through Context7 (Psycopg's closest indexed 3.3.8 docs,
then real execution on pinned 3.3.9; aio-pika docs for pinned 10.2.3). Dependency
versions were unchanged. No subagents, external messages, CI or deployment service
were used. Automated checks do not claim full partition coverage, HA, production
email delivery or exactly-once external effects. Later-spec functionality stays
explicitly unavailable.

A final source review checked the pinned driver's cancellation behavior: query
cancellation can perform additional bounded cleanup after the operation deadline.
An independent worker lease watchdog now stops local progression without waiting
for that cleanup. The reviewed implementation was rerun through the complete fresh
suite and Compose demonstration; commands/results are recorded in spec 01.

## Spec 02 planning

Codex read the verified spec 01 baseline, implementation, roadmap and authoritative
design/API records, using the small-project-plan skill to draft spec 02. The draft
covers scheduling, mock webhook failure/backoff/exhaustion and guarded manual retry,
with explicit proposed protocols, alternatives and deterministic verification controls.
The resume pointer and roadmap link were updated. No new recommendations were
treated as accepted; no application code/tests or runtime checks were performed.

## Spec 02 implementation

After the explicit implementation request, Codex read spec 02 and the existing
Store/worker/maintenance/harness. The user explicitly approved D1–D6 and the new
verification controls. Codex implemented scheduling, typed webhook failure,
ownership-checked failure history/backoff/exhaustion, guarded manual retry and
independent maintenance supervision without schema or dependency changes.

Tests use approved public HTTP/real processes and production Store with PostgreSQL.
Only test worker startup injects mock webhook outcomes by ID/cycle/attempt; real
1–2s delays remain. The wire proxy was extended to controlled rollback after COMMIT
reply loss, verifying failure, scheduler and manual-retry behavior in both outcomes.
Review caught a retry hazard: after failed reconciliation the worker must stay in
reconciliation mode before issuing another finalization write. The finalization
loop now enforces that, preserving the local action result without rerunning it.

Execution corrections: mounting the whole repository over /app masked the image's
virtual environment with host binaries. Formatting uses a /workspace mount instead;
fresh verification uses a built source snapshot without mounts. No subagents,
external messages, dependency upgrades, CI platform or deployment service were used.
The full fresh command and results are recorded in spec 02; finite fault coverage
does not claim exactly-once external effects, automatic crash recovery or full HA.

The first fresh broker-outage demonstration exposed a narrowed-exception regression:
ChannelInvalidStateError inherits RuntimeError, outside AMQPException. Worker and
publisher now explicitly retry that expected closed-channel condition while keeping
unrelated RuntimeError failures visible. The full fresh command was rerun after the
correction; final evidence below/spec 02 distinguishes it from the failed run.

All application checks and composed journeys passed on the corrected run. Teardown
then showed Compose down excludes detached one-off run containers. The demo now
owns its controlled worker in a context manager, stopping/removing that exact ID
on success or failure before project cleanup. The leftover owned container/network/
image were removed, and the fresh command was rerun to verify the complete cleanup.

Final fresh verification: `python3 scripts/check-spec02.py`, exit 0, project
`queuekit-spec02-19f0c1c3db08`: 53 tests passed in 76.49s, Ruff check/format passed,
all spec 01+02 Compose demonstrations passed. Independent Docker queries confirmed
no owned containers/network/volumes/image remained. Default backoff persistence
checks ran with 30s base; composed demo used base 1s/poll 0.1s. No recovery/HA or
production deterministic-outcome claim is made.

## Spec 03 planning

Codex used the small-project-plan skill to read the verified spec 02 baseline,
existing Store/Broker/API and test harness, and authoritative design/API records.
It drafted listing, cancellation, race/uncertainty and priority acceptance criteria,
with alternatives and explicitly unaccepted D1–D5/verification controls. It updated
the roadmap, resume pointer and open-question handoff. No application code/tests,
dependency changes, runtime checks, subagents or external messages were used.
Prior spec 02 evidence is attributed to its recorded run, not a new verification.


## Spec 03 delivery

The user requested implementation and explicitly confirmed all D1–D5 recommendations
and HTTP/Store/wire-fault/Broker/process verification seams before new tests were
written. Codex used small-project-delivery, TDD and codebase-design guidance to add
validated listing/pagination and locked DB-only cancellation behind the existing
Store interface, retaining existing transport/worker policies and schema/dependencies.

Initial real HTTP tests failed for missing listing (405), ignored query parameters
and missing cancellation (404), then passed with their implementations. Additional
real PostgreSQL, actual COMMIT-reply-loss, concurrent/controlled-race, fresh Broker
and externally gated worker checks exercised the approved behaviors. A newly expanded
scheduled-race fixture mistakenly submitted pending work; its zero-intent expectation
failed, and the fixture was corrected before final verification. No contract was
relaxed to pass tests. No internal Store/Broker mocks, subagents, external messages,
dependency upgrades, CI platform or external deployment service were used.

Fresh `python3 scripts/check-spec03.py` exited 0 for project
`queuekit-spec03-db7db210d40b`: 69 passed in 103.29s, Ruff check/format, all spec 01–03
Compose journeys and query-plan database cleanup passed. The final run built a
locked source image with no mounts and isolated volumes. Query plans for 2,000 rows
showed scan/filter indexes plus top-N sorting; current indexes were retained without
claiming scale performance. Non-preemption was verified with causal TCP action gates,
broker ready counts and actual API/worker subprocesses, rather than completion-time
guesses. Gate controls live only in a test worker entry point.

Independent Docker checks confirmed no containers/network/volumes/fresh image remained
for the final harness, and no containers/network/volumes for the separately owned
incremental-test project. Updated README, accepted design/decision/topic/open-question
records, resume pointer, coverage guide and ignored local interview note. Remaining
body-size, offset-scale, returned-priority, finite fault and no-recovery/exactly-once
limitations are explicit in spec 03. No later milestone was implemented.

## Spec 04 delivery

The user directly requested implementation of the linked spec on 2026-12-03. Codex
treated that as authorization for D1–D6 and its proposed verification controls,
superseding the earlier draft-only restriction. Used small-project-delivery, TDD
and codebase-design guidance; no subagents, dependency upgrades, external messages,
new public endpoint or schema migration.

Added token-preserving bounded recovery to Store, extracting only common concrete
failure persistence/backoff. Added an independent supervised maintenance loop and
positive finite recovery interval; tightened heartbeat/DB-timeout safety validation.
Uncertain renewal now pauses readiness and reconciles under the original job lock
before resuming. Unexpected heartbeat errors propagate, and signal drain rechecks
stop after DB probes. Existing runtime/transport architecture is retained.

Observed the initial recovery test fail for the missing Store operation, then pass
with its implementation. Real PostgreSQL tests cover persisted backoff/exhaustion,
concurrency/stale tokens/invariant rollback and actual lost COMMIT replies with the
original transaction still in flight. Real subprocess gates and wire interruption
cover worker death/retry/exhaustion, long renewal, outage pause/reconnect, drain and
unexpected task faults. Added a causal progression event to verify a test action
cannot cross its ownership gate during observed DB loss. No internal Store/Broker
mocks or production payload switches were introduced.

Corrected test controls during development: an invalid empty email subject; server
cleanup waiting for still-open gate clients (close clients before wait_closed);
missing migration of the incremental baseline DB; and a rollback trigger that
would reject a second mutation while still installed (inspect under lock, remove
fault, then retry). Unsafe shortened-lease fixtures now shorten DB timeouts too;
post-lock expiry fixtures use controlled near-term expiry and real lock waits.
No lifecycle/ownership requirement was relaxed to pass these checks.

An intermediate fresh run passed 85 tests but imported a Compose helper added after
its image snapshot was built; that journey failed for the absent test entry point.
Owned-resource cleanup was independently confirmed. Final evidence below uses the
frozen final application/test snapshot; earlier partial runs are not completion evidence.

Final deployment review removed maintenance’s RabbitMQ readiness dependency; its
DB-only loops must also be startable while the broker is unavailable. The Compose
journey restarts maintenance with RabbitMQ stopped and confirms it remains stopped.

Final `python3 scripts/check-spec04.py` exited 0 for
`queuekit-spec04-84aff117891f`: 87 passed in 173.22s, pinned Ruff check/format,
query plans and every spec 01–04 Compose journey. Additional pinned host-source
Ruff check/format passed for the final Compose-only adjustment. Actual Compose
execution verified maintenance restart while RabbitMQ remained stopped, active
action completion with broker down and DB-only recovery/scheduling followed by
restored delivery. Migration-failure gating, liveness and safe 503 checks passed.
The harness independently confirmed removal of its containers, volumes, network
and image. Separately confirmed incremental-project cleanup. Two earlier complete
86-test runs also passed, before the final publication-interruption check was added;
only the 87-test run is the final completion evidence.

Reconciled README, spec/roadmap/resume, decision/system/topic/open-question records,
test coverage and the ignored local interview note. No later milestone was built.
Coverage remains finite: separate Store commit-fault and worker wire-outage cases,
not an exhaustive combined partition/clock-jump/cancellation matrix. Real provider
effects, exactly-once execution, HA/throughput, report/batch execution and diagnostic
presence/health are not established by these tests.

## Spec 05 — report execution and resumable batches (2026-12-03)

Codex read the spec, repository guidance, delivery/TDD/design skills and production
ownership/retry/test harness code. The user directly requested implementation and
explicitly approved proposed HTTP/real-process, public Store/PostgreSQL, wire-fault
seams and bounded item gates before new tests. No subagents were used.

Implemented existing-schema submission enablement, report mock, one-step conditional
batch checkpoints, fresh locked checkpoint reconciliation, sequential resume and
incomplete-completion rejection. Reused existing recovery/reset/cancellation and
heartbeat/readiness/watchdog/finalization protocols. Production adds no endpoint,
dependency, migration, random batch/report failures or payload test switches.

Observed red submission/checkpoint/completion contracts before their implementations;
real-process report passed before batch execution was added. New checks use actual
PostgreSQL/RabbitMQ and separate roles. Extended test-only wire proxy selection so
one checkpoint COMMIT can lose its response while heartbeat/claim/read traffic stays
real. An initial process test closed that proxy before reconciliation could finish;
fixed its lifetime and removed the finite rollback trigger after the controlled
transaction resolves. Both commit and rollback then passed without action replay.
Pinned Ruff found test formatting issues, which were fixed. No ownership/lifecycle
requirement was weakened to satisfy tests.

Targeted new checks passed (24 scenarios), followed by two additional late-owner/
manual-cycle uncertainty scenarios. Final fresh complete harness results and cleanup evidence are recorded below. Documentation and
an ignored local interview note explain trade-offs. Coverage remains finite: no real
provider/file generation, exactly-once effects, exhaustive fault matrix, historical
per-attempt item attribution, performance/HA or spec 06 health/presence claims.


Final `python3 scripts/check-spec05.py` exited 0 for
`queuekit-spec05-bc624bd0a6fb`: 113 tests passed in 263.96s, pinned Ruff check/format,
query plans and every spec 01–05 composed journey. The report returned a mock URL;
GET/list showed batch 33.33%, SIGKILL/recovery produced a replacement beginning at B,
and public Store history showed lease_expired then completed. Migration gating,
liveness and safe 503 checks passed. The harness independently confirmed removal
of all owned containers, volumes, network and unique image. Incremental project
containers/volumes/network were separately confirmed absent; the shared development
image tag was retained. An earlier snapshot passed 111 tests but stopped at the test
Ruff line-length issue; it also cleaned up. Only the 113-test final snapshot is
completion evidence. Source Ruff and diff whitespace checks passed. No runtime code
changed after that snapshot; final updates record evidence and reconcile comments.

## Spec 06 implementation and verification — 2026-12-03

User requested implementation and explicitly approved D1–D6 plus expanded real-service
seams and test-only concurrency/stall controls. Codex implemented supervised presence,
read-only diagnostic statistics and passive broker inspection, exact /health policy,
shared JSON role logging, liveness-only container probing and the complete owned
Compose verification harness. No package/server upgrades, migration or network
research was required. Existing source and pinned client implementation were read.

Observed failing Store presence, worker busy/drain, HTTP health and process-log
contracts before their implementations. Real DB locks and authenticated wire reply
loss exercise bounded failure; repeated batches of concurrent HTTP calls exercise
one shared probe, socket cleanup and restored health. Tests continue through public
HTTP, Store and broker/process seams; no production fault endpoints were added.

Review identified that normal Psycopg cancellation can add ten seconds, affecting
both diagnostics and final reporting. Health therefore owns connections in one
killable probe subprocess; presence closes its private autocommit socket before
cancelling the query. A further idle-exit review added a best-effort draining report
inside the existing shutdown budget. Structured exception diagnostics intentionally
omit raw messages/source/locals; earlier free-text fault assertions were updated to
role_failed/error_type events while retaining process exit and lifecycle assertions.
Pinned Ruff corrected formatting. Full final evidence and any harness corrections
are recorded in spec 06; targeted passes alone are not completion evidence.

Further review reproduced a real late-write bug: a BEFORE INSERT advisory-lock gate
let an uncertain busy report commit after a newer draining report. The failing test
observed busy overwrite draining. Presence now confirms DB time before issuing its
write and conditionally accepts only newer timestamps. This retains the existing
schema and protects mode ordering after socket closure. The owned Compose restart
also exposed that Docker can remap an ephemeral host port on restart; the harness
now rediscovers the API port. The earlier full snapshot passed its tests but failed
that restart check, and independently cleaned up; it is not final completion evidence.

Production-entry review found that python -m assigns __main__, bypassing configuration
limited to the queuekit logger. A new actual production-entry worker test failed
without claim/outcome events; canonical worker/maintenance logger names fixed it.
The composed check now requires job/claim/outcome/publication events, not merely
role metadata. The in-progress intermediate gate was stopped for this correction.
That interruption exposed an attached one-off container racing Compose down. Cleanup
now explicitly removes containers bearing only its random owned project label before
down, then verifies all inventories and the unique image. A controlled live-one-off
failure check passed and is included in the final harness as check-cleanup.py.
Earlier 123/124-test snapshots, the interrupted snapshot and the temporary helper
interface mismatch are not final completion evidence. Source/helpers remain fixed
during the final run. All intermediate owned resources were separately reconciled.

The stable 0a55a18 run passed 126 tests, lint/format, plans and all prior composed
journeys, then exposed an overly strict log assertion against a newly recreated idle
worker whose earlier container logs had been discarded. The operational demo now
completes a fresh job on that current production worker before asserting its events.
The failed gate independently cleaned up. This is a harness correction; runtime
code and the 126-test suite are unchanged. Final completion still requires the
corrected complete gate to exit successfully.


Final complete `python3 scripts/check-spec06.py` exited 0 on source
`0de6aa15715e3655161f9bd8c2d7f3f5b6ba55a5`, project
`queuekit-spec06-89d6e4908a42`: 126 tests in 300.74s, pinned Ruff, 2,000-row listing/
diagnostic plans, all spec 01–06 Compose journeys, production contextual logs,
retained-volume restart/result/key binding, liveness/outage/migration gating, and
independently confirmed cleanup. The reproducible live-one-off failure cleanup check
also passed. A separate corrected operational demo passed all modes/log/restart
checks and development-project cleanup. Earlier failed/interrupted gates remain
historical. Runtime/harness/test files were unchanged during the successful final
run; subsequent edits only close documentation. No network research, dependency
upgrade, migration or external submission was performed. Finite race/fault tests,
reported presence and local timing tolerances do not imply production SLO/HA,
maintenance progress, bounded retained storage or exactly-once external effects.


## Job Log model — 2026-12-04

Codex rechecked the assignment's optional Job Log shape and corrected an earlier
inference that it required persistent storage. The user explicitly excluded
persistence, accepted job_id/level/message/metadata/timestamp and requested
implementation plus regressions on impl/server-gaps. An earlier same-transaction
DB logging proposal was rejected after discussing business/logging failure
coupling; no persistence mechanism was implemented.

Codex added a dedicated Pydantic JobLog output model and integrated it centrally
with JsonFormatter for job-associated records across existing roles. It reused
allowlisted diagnostic context and preserved established event/severity/top-level
fields. Non-job operational output and stderr destination remain unchanged. No
migration, business transaction, database handler, retrieval API or dependency
upgrade was added.

Verification reuses the approved real HTTP/production process-output seam. The
extended logging assertion failed first with KeyError: level (one failed, one
passed), then both targeted logging tests passed in 12.05s against isolated real
PostgreSQL/RabbitMQ. Both projects independently confirmed resource cleanup.
Final complete regression evidence follows.

Full gate: `python3 scripts/check-spec06.py` exited 0 in isolated project
`queuekit-spec06-29e52ae4854b`: **128 passed in 310.03s**, Ruff lint and format
(56 Python files), representative query plans, all spec 01–06 Compose journeys,
three-role JSON logs, recovery/batches, retained-volume restart and independently
confirmed success/failure cleanup passed. The runtime/test source snapshot was
unchanged after this successful gate; subsequent edits only record evidence.
Targeted logging tests separately passed 2/2 in 12.05s after the deliberate red.
No frontend code changed; no frontend-specific checks were rerun.


## Gap implementation session — 2026-12-04 (in progress)

Codex read gap handoffs, architecture and test harness before changes. User
authorized four sequential tasks; runtime timeout, DLQ and autoscaler policy
choices still require agreement. JobLog remains JSON output only.
For two-worker verification, Codex extended the existing arrival helper to accept
unordered arrivals and wrote a real HTTP/process/Store/Broker scenario. A deliberate
single-worker control failed at the second arrival; the two-worker version passed
1 test (10 deselected) in 9.21s in fresh isolated Compose storage. Both runs
independently verified owned cleanup. Development storage was never targeted.
Full isolated gate exited 0 in project `queuekit-spec06-6eb58ed01819`: **129 passed in 304.92s**, Ruff lint/format (57 files), query plans, all spec 01–06 Compose journeys, retained restart and independently confirmed cleanup. Timeout/DLQ/autoscaler are not implemented yet.


## Runtime timeouts — implementation and targeted checks

User accepted the explained policy and requested a local interview note. Codex
added ignored `interview-prep/job-timeouts.md` covering choice, reasons, alternatives,
pros/cons, limits and follow-ups, and synchronized authoritative policy records.
The first held-action HTTP/process/Store test failed before implementation (no
execution timeout), then passed in 9.49s. A fixed asyncio monotonic budget now
wraps actions/batch checkpoints, excludes finalization, and distinguishes its own
expiry from operation TimeoutError. Existing fail/reconcile/lease supervision is
reused with no schema/API change. Configuration is positive finite, defaults to
60s and is exposed in Compose/.env.example.

Further approved-seam checks passed: 8 in 58.22s (retry/exhaustion, below-limit
success, prefix resume, committed/rolled-back completion reply loss past budget,
drain/owner precedence and invalid configuration), plus 3 in 27.27s (DB pause and
committed/rolled-back checkpoint uncertainty at expiry). All targeted projects
independently confirmed cleanup. A composed file-gate timeout/retry journey is
added to the full gate; the test subprocess allowance grew from 360 to 600s for
the expanded real-service suite. Full changed-source gate is running, not yet
claimed as passed. No new fault seam/control or frontend feature introduced.


The user subsequently explicitly deferred autoscaling for this session. Codex
recorded the presented host-side controller as unaccepted and stopped autoscaling
work; no autoscaler source, tests or controls were written. Complete the agreed
DLQ after timeout verification instead.


The user then explicitly deferred DLQ implementation to a new session too. Codex
consolidated the accepted classification, confirmed handoff, compatibility,
retention/metadata, CLI behavior and verification seams into docs/gap-tasks/dlq.md,
with a concrete TDD/evidence sequence and limitations. No DLQ source, tests, CLI or
topology was implemented. Current scope is finish timeout verification and leave
both DLQ and autoscaling implementation for later sessions.


Final current-session gate: `python3 scripts/check-spec06.py`, project
`queuekit-spec06-990e6d269994`, exited 0: **140 passed in 403.71s**, pinned Ruff lint/
format (59 files), representative query plans, all prior Compose journeys,
retained-volume restart, new renewable-action timeout/successful retry, migration-
failure gating and independent success/failure cleanup. Runtime/test source was
unchanged after the successful gate; subsequent edits only record evidence and
consolidate deferred-feature specifications. No frontend changes/checks. Final
scope: two-worker proof and runtime timeouts implemented; DLQ is agreed
specification only; autoscaling explicitly deferred and unimplemented.

# AI Tool Usage

## Tools I Used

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

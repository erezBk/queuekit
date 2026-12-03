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

# Spec 00 — Environment readiness

Status: complete — implemented and verified on 2026-12-03.
Selected pins, compatibility sources and trade-offs: [tooling record](00-tooling.md).

## Outcome

A subsequent implementation chat can reproduce the environment from repository
files, connect to PostgreSQL and RabbitMQ using the selected Python clients from
the application container, and rerun documented smoke commands.

## Scope

- Verify Docker CLI, a reachable Docker daemon and Docker Compose v2. Inspect
  existing installation before installing or changing host tools.
- Select and pin compatible stable Python, PostgreSQL, RabbitMQ, direct SQL driver,
  asynchronous broker client, FastAPI/Pydantic, migration runner and development
  tooling. Verify current official documentation at execution time. Record reasons
  and compatibility evidence; do not treat historical researched versions as pins.
- Commit reproducible dependency metadata/lock and container build instructions.
  Install the dependencies needed for the known architecture; add newly justified
  dependencies later rather than anticipating every possible package.
- Configure local Compose networking, isolated development credentials, persistent
  service volumes and readiness checks. Supply .env.example and ignore real secrets.
- Verify RabbitMQ's selected version supports the agreed durable quorum queue and
  all three application priority levels; select/document mapping and required
  configuration without changing the accepted returned-message exception.
- Provide an application image usable by the future API, worker and maintenance
  roles. Real role behavior and lifecycle orchestration belong to later specs.
- Verify the migration runner can connect/run on a disposable database; the agreed
  application schema and ownership transactions belong to spec 01.

## Completion criteria

1. Documented commands resolve/install locked Python dependencies and build the
   application image without manual edits to generated artifacts.
2. Compose configuration validates; PostgreSQL and RabbitMQ start and become ready
   within bounded waits. Startup failures provide actionable diagnostics.
3. From the application container, the selected SQL driver authenticates, performs
   a simple query and demonstrates commit/rollback using disposable smoke data.
4. From that same runtime/network, the broker client authenticates, declares an
   isolated durable quorum smoke queue with the intended settings, publishes with
   a positive broker confirmation and verified routing, receives and acknowledges
   the message. A controlled ready backlog verifies distinct 1–3 priority mapping;
   this does not replace the later application priority scenario.
5. Restarting dependency containers with their retained volumes preserves committed
   smoke data and a confirmed persistent, unconsumed smoke message. After checking,
   clean up only named smoke resources. Never delete unrelated volumes or queues.
6. A repeat run succeeds without leftover smoke resources causing conflicts. The
   documented fresh-environment path is also verified using isolated project/volume
   names, without destroying existing development data.
7. README records prerequisites, exact startup/smoke/shutdown commands, configuration,
   expected outcomes and common observed failures. Record actual versions and check
   results here, so another chat can continue without repeating discovery.

These are environment/client smoke checks, not lifecycle test implementation.
They establish connectivity and basic configured service behavior; they do not
prove application idempotency, claim safety, recovery, health policy or capacity.
Public application/persistence test seams still require confirmation.

## Execution order

1. Inspect host capabilities, existing project files and installed tools.
2. Resolve versions/tooling using official compatibility documentation; record
   consequential choices in existing design records before relying on them.
3. Add dependency metadata, container/configuration files and repeatable smoke commands.
4. Run readiness, client round-trip, restart and repeatability checks; fix observed
   failures. Keep finite deadlines and isolated resources.
5. Record evidence and limitations, then proceed to spec 01 planning/implementation.

## Evidence

Verified on macOS ARM64 / Docker Desktop Linux containers on 2026-12-03.
Docker CLI/server 29.7.2; Compose 5.5.0 supports the required Compose v2 syntax.
Docker was installed but initially stopped; started the existing installation.
No host tool installation/replacement was required. Dependency resolution used a
temporary uv 0.13.12 binary because host uv 0.8.14 could not locate the initially
considered Python 3.14.10. Final Python is 3.15.2, with compatible binary wheels.
All four base/service images are pinned by version plus registry digest.

| Criterion | Executed evidence | Result |
| --- | --- | --- |
| 1 | `uv sync --locked` using uv 0.13.12; `docker compose build app`; container `uv sync --locked --no-dev --no-install-project` | Pass, generated lock with hashes; host and Linux ARM64 install |
| 2 | `docker compose config --quiet`; `up -d --wait --wait-timeout 180 postgres rabbitmq` | Pass, both dependencies healthy |
| 3 | `sh scripts/check-environment.sh` runs Psycopg in app container | Pass, SELECT plus committed row and deliberately rolled-back row; fresh connection after restart sees only committed row |
| 4 | Same smoke command: aio-pika persistent mandatory sends with positive Basic.Ack, whole backlog published before receiving | Pass, durable quorum queue; order 3, 2, 1; manual acknowledgements |
| 5 | Same command restarts both dependencies with retained volumes, verifies token message and SQL row | Pass, persistent unconsumed message and SQL row survived; named schema/database/queue cleaned |
| 6 | Final script ran twice consecutively on `queuekit`; same files copied without venv/cache/.env to isolated `/tmp/queuekit-clean-final-…`, run with `COMPOSE_PROJECT_NAME=queuekit-fresh-final` | Pass, both repeat runs and fresh volume run exited 0, including cleanup |
| 7 | README contains setup/smoke/shutdown, isolation, tooling, outcomes and observed failures | Complete |

The disposable migration check applies a Yoyo SQL migration through its Psycopg 3
backend, verifies it is recorded, rolls it back and checks table absence, then drops
only its uniquely named database. No application schema/migration is installed.
Actual runtime versions: Python 3.15.2; PostgreSQL 19.0; RabbitMQ 4.4.1;
Psycopg 3.3.9; aio-pika 10.2.3; FastAPI 0.165.1; Pydantic 2.14.4;
Uvicorn 0.55.0; Yoyo 9.0.0. FastAPI/Pydantic imports were also exercised in the
application image. Ruff check/format, shell syntax and `git diff --check` pass.

Observed and fixed: quorum queues reject queue.delete with `if-unused=True`;
cleanup now deletes only the random run-owned queue without that flag. The failed
run's named queue was removed and final inspection found no smoke databases,
schemas or queues. A Compose project-name mismatch during setup was corrected with
an explicit default name. Early temporary projects are disposable, separate from
`queuekit`. Host Python TLS metadata retrieval failed with its certificate store;
system curl and uv fetched metadata/packages with certificate verification intact.

Limitations: verified on ARM64 only; this is ordinary single-node retained-storage
restart evidence, not HA, host-power-loss durability, capacity or lifecycle safety.
No API/worker/maintenance behavior, application queue, application schema or public
test seam is implemented. These remain for spec 01 and subsequent milestones.
Future runtime failures still need application handling.

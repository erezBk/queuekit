# Spec 00 — Environment readiness

Status: setup milestone requested by user; completion criteria drafted. Not executed.
Dependency choices and numerical pins are still open.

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

Not run. Populate with actual versions, commands, outcomes and remaining blockers.
Successful setup reduces environment uncertainty; future implementation must still
handle runtime service failures and may require dependency adjustments.

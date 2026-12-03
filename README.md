# QueueKit

Distributed background job processing assignment. Spec 00 provides a reproducible
Python environment and real PostgreSQL/RabbitMQ probes. API, worker, maintenance
and application schema are upcoming milestones; there are no job endpoints yet.

## Prerequisites and configuration

Install Docker Desktop (or Docker Engine plus Compose), start its daemon, and verify:

```sh
docker version
docker compose version
```

Compose v2 syntax is required; this environment was verified with Docker 29.7.2
and Compose 5.5.0 (also accepts that syntax). The full smoke command also needs a
host `python3` for a random resource token. No host database/broker installation or
host Python dependencies are required. Downloads require registry/PyPI access.

From the repository root:

```sh
cp .env.example .env
docker compose config --quiet
docker compose build app
docker compose up -d --wait --wait-timeout 180 postgres rabbitmq
```

The example credentials are for isolated local development. Configure URL-safe
values in `.env` before first startup. Real `.env` files are ignored. Services use
the Compose network (`postgres:5432`, `rabbitmq:5672`), without host port exposure.
Named volumes retain service data. Keep the RabbitMQ hostname/node identity stable.
Changing initialization credentials does not change users inside existing volumes;
restore the matching configuration or change users through the service admin tools.

## Environment smoke checks

```sh
sh scripts/check-environment.sh
sh scripts/check-environment.sh
```

Each invocation builds from the lock, waits at most 180 seconds for readiness,
and runs probes as the non-root application user on the Compose network. It checks
Yoyo migration apply/record/rollback in a disposable database, SQL authentication,
query/commit/rollback, a durable quorum queue, positively confirmed mandatory
persistent publishes, priority backlog order 3 > 2 > 1, receive/ack, and retained SQL
and broker data across dependency restart. A second invocation demonstrates reuse.
Expected output includes `PASS` for each probe and the environment smoke.

**The smoke command restarts this project's dependency containers.** Run it while
no application work depends on them. It deletes only its random smoke schema,
database and queue. It leaves service containers and volumes available. On failure
it prints service status and recent logs, then attempts cleanup. A failed cleanup
prints the token and project; rerun it using:

```sh
docker compose -p PROJECT run --rm -T app python scripts/environment_smoke.py cleanup TOKEN
```

The fresh-environment check uses a separate project and separate volumes:

```sh
COMPOSE_PROJECT_NAME=queuekit-fresh sh scripts/check-environment.sh
# Only these disposable fresh-check volumes are removed:
docker compose -p queuekit-fresh down -v
```

Use a new project name if `queuekit-fresh` already contains data you need. Normal
shutdown preserves development data:

```sh
docker compose down
```

Do not use `down -v` on the development project to fix a startup issue.

## Python tooling

The container uses pinned uv 0.13.12 and Python 3.15.2. For local editing install
that uv release, then:

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
```

`uv.lock` pins transitive packages and distribution hashes. `pyproject.toml` pins
direct dependencies. To change dependencies, edit metadata then regenerate using
the pinned uv release and review the lock. No generated file edits are needed.
pytest is installed for later behavioral milestones; no application tests exist.
The smoke probes are infrastructure evidence, not application lifecycle tests.

## Troubleshooting

- Missing Docker socket / cannot connect: start Docker Desktop and check the selected
  context with `docker context show`, then rerun `docker info`.
- Older uv cannot locate Python 3.15.2: use uv 0.13.12 or the container workflow.
- Readiness failure: inspect `docker compose ps -a` and
  `docker compose logs --tail=80 postgres rabbitmq`; check Docker memory/disk space.
- Authentication failure after editing `.env`: initialized volumes keep original
  users/passwords. Use matching values; do not delete unrelated data.
- Image/package download failures: verify registry/PyPI connectivity and system
  certificate trust. A host Python certificate-store failure was observed during
  metadata discovery; system curl and uv downloads succeeded with verification.
- A smoke failure is a nonzero exit, even if cleanup succeeds. Keep diagnostics and
  retry after resolving the service error. Concurrent probes use unique resources,
  but restarting the same dependency project concurrently is unsupported.

## Architecture and records

The future API, independent worker and maintenance roles share the same image;
commands can override its default smoke-help entry point. PostgreSQL owns lifecycle
state; RabbitMQ carries execution prompts. A single retained broker node offers
ordinary restart persistence, without broker HA. Native returned-message priority
exceptions remain accepted. No application queue is created by setup.

See [system design](docs/system-design.md), [assignment plan](docs/assignment-plan.md),
[spec 00 evidence](docs/specs/00-environment-readiness.md),
[tooling choices and sources](docs/specs/00-tooling.md), and [decisions](DECISIONS.md).

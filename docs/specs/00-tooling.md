# Spec 00 tooling and compatibility record

Selected during authorized spec 00 implementation on 2026-12-03. Numerical pins
live in `.python-version`, `pyproject.toml`, `uv.lock`, Dockerfile and Compose.

| Component | Pin | Reason / compatibility evidence |
| --- | --- | --- |
| Python | 3.15.2 | Current stable Python; PyPI supplies Psycopg and Pydantic-core cp315 wheels for macOS ARM64 and Linux ARM64; locked installation and container probes verify runtime compatibility. |
| PostgreSQL | 19.0 | Current stable server; direct SQL and standard transactions suffice. Official container stores data under `/var/lib/postgresql` on this release. |
| RabbitMQ | 4.4.1 | Current stable release; quorum strict priority is available since 4.3. Older two-bucket quorum priority cannot preserve three distinct levels. |
| uv | 0.13.12 | Current stable resolver; hash-bearing cross-platform lock and locked container install. Existing host uv 0.8.14 could not locate the initially evaluated Python 3.14.10; a temporary pinned binary generated the lock without replacing host tooling. |
| Psycopg | 3.3.9, binary + pool extras | Direct SQL, sync migration tooling and async application operations using one driver family. Binary wheels avoid a compiler/libpq installation; pooled application behavior remains for later specs. |
| aio-pika | 10.2.3 | Async AMQP, publisher confirmations, mandatory-return exceptions and manual acknowledgements. Future reconnect/claim protocol still requires design. |
| FastAPI / Pydantic | 0.165.1 / 2.14.4 + email | Agreed API stack; email extra supplies agreed EmailStr validation. |
| Uvicorn | 0.55.0 | Minimal ASGI server without optional performance extras. |
| Yoyo migrations | 9.0.0 | SQL-first versioned migrations with apply/rollback and a Psycopg 3 backend. Avoids introducing SQLAlchemy solely for Alembic. Application schema is spec 01. |
| pytest / Ruff | 9.2.0 / 0.17.6 | Future behavioral test runner and one formatter/linter. No application test seam is implied by installing pytest. |

All package versions were obtained from PyPI's project JSON metadata and resolved
with uv. Real application-container checks supply execution evidence separately in
[spec 00](00-environment-readiness.md); resolving metadata alone is not proof.

## Broker settings

Use one durable quorum queue, application priority mapped identically to AMQP
priority 1, 2, 3. Quorum queues support native 0–31 priorities without
`x-max-priority`. Publish persistent messages to the default exchange with the
exact queue routing key, `mandatory=True`, publisher confirms, and
`on_return_raises=True`; require positive Basic.Ack. The smoke check publishes a
complete backlog before receiving, then checks 3, 2, 1 and acknowledges each.
The accepted native returned-message exception is unchanged.

Declare `x-delivery-limit=-1`: RabbitMQ's default 20 failed deliveries can otherwise
drop a prompt, contradicting the agreed no intentional retention drop and deferred
DLQ. Cost: poison/unresolved prompts can cycle indefinitely; future workers must
pause and bound unresolved-delivery handling. This does not alter DB attempts.
Use `x-overflow=reject-publish`, no TTL, idle expiry or queue length limit. This does
not promise unlimited capacity. Single node plus retained storage verifies ordinary
restart persistence, not HA or disk-loss protection. The smoke queue alone is
created now; the shared application queue belongs to spec 01.

Compose publishes no host ports; clients run on its project-scoped network. Separate
named volumes and a stable broker hostname preserve service identity across recreation.
Local credentials are configurable, isolated development defaults, never production
secrets. Existing initialized volumes retain their original credentials.

## Official references consulted

- [Python releases](https://www.python.org/downloads/)
- [PostgreSQL supported releases](https://www.postgresql.org/support/versioning/)
- [Official PostgreSQL image](https://hub.docker.com/_/postgres)
- [RabbitMQ release information](https://www.rabbitmq.com/release-information)
- [Quorum priority, retention and return semantics](https://www.rabbitmq.com/docs/quorum-queues)
- [aio-pika confirmations](https://docs.aio-pika.com/rabbitmq-tutorial/7-publisher-confirms.html)
- [Psycopg installation/support](https://www.psycopg.org/psycopg3/docs/basic/install.html)
- [Yoyo project metadata and documentation links](https://pypi.org/project/yoyo-migrations/)
- [uv Docker integration](https://docs.astral.sh/uv/guides/integration/docker/)

The upstream Yoyo documentation URL was inaccessible through web retrieval;
installed backend code and disposable apply/rollback are the compatibility check.

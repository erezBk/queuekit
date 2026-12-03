# Database and API stack

## Agreement

On 2026-12-03, the user explicitly selected:

- PostgreSQL for relational persistence.
- FastAPI with Pydantic for the API, data modeling and input validation.

This resolves product/framework selection only. Design discussion continues before
coding; no application implementation is authorized by these choices.

## Fit and trade-offs

PostgreSQL will implement the already agreed relational source of truth and
transactional job/outbox boundary. Exact queries, locking, isolation and clock
semantics still need design; selecting the database does not prove concurrency safety.
The cost is operating a separate database service and managing schema changes.

FastAPI and Pydantic establish a shared API/model/validation stack. Keep request
validation separate from persisted lifecycle and ownership checks: valid input alone
does not authorize a job transition. Pydantic models do not settle the persistence
mapping or require one model to serve API, domain and storage purposes.

The user selected these technologies directly; no comparative evaluation or benchmark
was performed this turn. Other relational databases or Python API frameworks were
not chosen. Their relative suitability is not asserted here.

## Follow-ups still open

- Concrete version pins under the latest-stable-compatible policy; dependency tooling.
- Particular async-capable database driver/access layer and migration tooling; direct driver without ORM is now agreed.
- Schema, constraints, indexes, transaction/locking and database clock semantics.
- Request/response and job-type payload/result models, coercion/strictness rules,
  validation error representation and remaining endpoint contracts.

No SQLAlchemy, SQLModel, driver, migration tool or version pin is implicitly agreed.
Existing RabbitMQ protocol follow-ups remain open; the next previously planned
question is broker/client version selection. No new proposal awaits user input.

## Clarification: versions

Versions means specific releases of the selected technologies, chosen for compatibility
and reproducible setup. Technology choice is already agreed; no particular release
was proposed or selected in this clarification. This setup detail need not interrupt
the current design discussion.

## Agreement: release policy and database access

User selected latest stable compatible releases as the default for this assignment.
Choose and verify concrete releases during dependency setup, then pin them for
reproducibility; this is not an automatic upgrade policy. No numeric pins selected
this turn, and no research performed to establish current latest releases.

Use a PostgreSQL database driver directly with SQL; no ORM. The particular driver,
pooling and migration tooling remain open. Hide SQL, driver objects and persistence
mechanics behind a small persistence module interface used by callers and behavioral
tests. Future implementation changes should preserve function signatures and the
observable contract: atomicity, ownership conditions, return values and error modes.
Signatures alone cannot guarantee substitutability. Keep multi-write operations such
as job-plus-outbox creation and claim-plus-attempt recording atomic inside the module.
No alternate adapter, generic CRUD framework or exact test harness is selected.

Reasons: explicit SQL/control with an encapsulated implementation that can change
without changing callers. Trade-off: we own mapping, SQL and transaction handling;
an ORM could provide mapping conveniences but is not selected. Replacing the driver
still requires verification of real PostgreSQL transaction/concurrency behavior.

User redirected the next discussion to four-table schema design: jobs, job_attempts,
outbox and workers. Queue protocol follow-ups remain open and are parked for now.

## Spec 00 implementation selection

The user's spec 00 implementation request authorizes setup choices. Selected
Psycopg 3 binary/pool, Yoyo SQL-first migrations, uv, Python 3.14 and the pinned API
stack; see [tooling record](../specs/00-tooling.md) for exact versions, alternatives,
compatibility sources and evidence links. This supersedes the setup-only open
items above; persistence interfaces, SQL ownership/clock mechanics remain open.

# Implementation spec roadmap

Status: specs 00–05 are implemented and verified. The fresh spec 05 harness passed
113 tests, Ruff, query plans, all Compose journeys and independently confirmed cleanup. The user
requested implementation and explicitly approved expanded seams and bounded item
gates on 2026-12-03, superseding its draft-only handoff. Spec 06 is drafted; its operational proposals and expanded test seams await review,
without implementation authorization. See each spec's completion evidence.

## Purpose and authority

Turn the [system design](../system-design.md) into sequential, demonstrable
increments. The [API contract](../design-questions/09-api-contract.md) supplies exact
public models; the [assignment plan](../assignment-plan.md) supplies requirements;
the [open register](../open-design-questions.md) preserves unresolved contracts.
Specs must link to these sources and surface conflicts rather than reinterpret them.

A spec is one coherent implementation milestone, potentially containing several
small test-first steps. It is not one service, table, endpoint, or test. The agreed starting sequence is setup followed by six behavioral milestones;
split a milestone further only if concrete implementation needs justify it.

## Agreed milestone sequence

| Spec | Demonstrable outcome | Included work | Decisions needed before the affected work |
| --- | --- | --- | --- |
| [00 — Environment readiness](00-environment-readiness.md) | Reproduce the development environment and verify real database/broker connectivity from the application container | Dependency lock, pinned images, Dockerfile/Compose, configuration, service readiness, direct SQL and broker round-trip smoke checks, recorded commands/evidence | Compatible runtime/server/client pins, driver/tooling, migration runner, essential broker configuration and priority mapping |
| [01 — Submit and complete a job](01-submit-and-complete.md) | Start the real services, submit an immediate mock email job, retrieve its successful result | Application schema migrations, API/worker/maintenance entry points, submission/retrieval, agreed validation and idempotency, atomic job/outbox write, confirmed publication, conditional claim and attempt row, lease renewal, acknowledgement, conditional completion, dependency-free liveness | DB time/locking and submission arbitration, application publish/receive protocol and bounded queue operations, uncertain submission/claim handling, basic worker shutdown policy |
| [02 — Schedule, fail, and retry](02-schedule-fail-and-retry.md) | A future job waits until eligible; a controlled webhook failure retries with backoff, exhausts its budget, and can receive one guarded manual retry cycle | Shared scheduler path, webhook mock, attempt finalization, automatic retry/error summaries, exhaustion, manual retry/reset and expected-cycle conflict handling | Scheduler polling/selection and transactional protocol, deterministic failure/time controls |
| [03 — Inspect and control queued work](03-inspect-and-control-queued-work.md) | List/filter jobs, cancel waiting jobs, and demonstrate priority selection over a controlled backlog | Listing/pagination, cancellation and claim races, scheduled cancellation, outbox ordering and available-queue priority verification | Remaining request limits, list queries, controlled priority-test setup respecting the returned-message exception |
| [04 — Recover safely from failures](04-recover-safely-from-failures.md) | Kill an active worker and observe recovery; restore dependencies and observe safe continuation without stale writes | Expired-lease recovery, outage pause/reconnect, conservative local lease tracking, uncertain-write reconciliation across mutations, duplicate/redelivery scenarios, supervised maintenance failures, full graceful shutdown/draining | Recovery serialization, operation/outage timeouts, lease tracking, shutdown bounds and abandonment behavior |
| [05 — Execute reports and resumable batches](05-execute-reports-and-resumable-batches.md) | Retrieve a report URL; observe batch progress, automatic checkpoint resumption, and manual-reset behavior | Report mock, batch handler/checkpoints, progress/results, checkpoint/finalization races and exhaustion | Deterministic interruption controls; any still-relevant checkpoint constraints. Future real external-action keys remain out of scope |
| [06 — Operate and submit the system](06-operate-and-submit-the-system.md) | A fresh checkout starts reproducibly, exposes agreed diagnostic health, and passes the complete behavioral suite | Worker presence and health statistics/probes, structured contextual logging completed across roles, clean startup/restart checks, README examples, DECISIONS and AI_USAGE reconciliation, submission evidence | Bounded health probes, worker registry cleanup and remaining delivery-scope gaps |

Complete spec 00 first, then implement the behavioral specs in order. Setup has
a concrete completion gate: successful client operations against both real services
from the application runtime. Spec 01 remains the first complete user journey.
Logging, documentation and tests accompany every spec; spec 06 closes gaps and
checks the integrated delivery rather than postponing all verification until the end.

## Safety across incremental delivery

Earlier milestones are incomplete releases, not permission to contradict agreed
invariants. Spec 01 must already protect claim ownership, commit uncertainty and
duplicate delivery. It must not execute blindly and leave safety for spec 04.
Until automatic recovery is added, a crashed PROCESSING job can require later
recovery work; explicitly document that interim limitation. Scheduling and failing
handlers enter with spec 02; the API must not silently accept unsupported journeys
and imply they work in earlier milestones. Record temporary supported scope.

Broker priority mapping is selected and smoke-checked in spec 00 even though its full behavioral
demonstration is spec 03. Basic shutdown must preserve ownership safety from spec
01; spec 04 completes and verifies the agreed operational behavior. Required table
layouts may be installed together without building all associated features at once.

## Contents of each detailed spec

1. Observable outcome, scope and explicit exclusions.
2. Dependencies and exact authoritative contract links.
3. Numbered acceptance criteria, including relevant races and failure outcomes.
4. Proposed implementation decisions, alternatives and accepted costs; distinguish
   accepted design from recommendations and unresolved blockers.
5. Proposed behavioral test seams, real/substituted dependencies, deterministic
   controls, coverage and gaps, local execution and CI execution if required.
6. A short sequence of end-to-end implementation steps and reproducible demo.
7. Completion evidence and remaining limitations.

Spec 00 now defines the setup gate. Resolve its tooling choices and execute it
before starting spec 01. Spec 01 is implemented with accepted protocols and real-service behavioral seams. Expand later specs
before their implementation, using lessons from earlier slices. This avoids six
large speculative implementation prescriptions while keeping total scope visible.
Do not turn every open question into another spec: resolve it in the milestone
that first depends on it, recording consequential decisions in existing topic docs.

## Agreed handoff cycle

Keep this complete roadmap, but prepare detailed specs sequentially. Implement and
verify spec 00 before writing spec 01; repeat for each subsequent milestone.
Each milestone closes with acceptance evidence, code/design reconciliation,
remaining limitations and a commit. Draft the next spec from that verified baseline
plus authoritative design/API contracts. Existing code does not override agreed
requirements; surface discrepancies. Review future milestones and shared invariants
at every step to avoid local decisions that obstruct later work.

A fresh session may implement each spec. Preparing the next spec may happen after
verification in the same session or in a fresh planning session, using recorded
commands, outcomes and commit identity. Test seams still require confirmation.

## Verification direction — accepted for spec 01

Primary seam: public HTTP API against real PostgreSQL and RabbitMQ with real API,
worker and maintenance processes. Observe results/status through HTTP; use process
control for startup, worker death and dependency interruption. Substitute only
external mock action outcomes and time/randomness where necessary for deterministic
scenarios. Use bounded polling and isolated test data; avoid assertions about
internal collaborator calls. This covers integrated lifecycle behavior but cannot
alone demonstrate all transaction interleavings or an ambiguous commit.

Secondary seam: a small public persistence interface against real PostgreSQL for
atomic claims, stale-token rejection, idempotency arbitration and transaction
outcome scenarios that HTTP cannot reliably orchestrate. Spec 01 records the implemented production operation interface and real-server fault controls.
These checks cannot prove broker delivery or whole-process behavior.

Broker protocol scenarios should exercise the real selected client and broker,
with controlled backlog/receive capacity and restart or connection faults where
needed. Confirm whether these fit the process harness or need a separate public
transport seam after selecting the client. No performance or HA claim is implied.

The six required test areas map to specs 01 (submission/retrieval, completion,
idempotency), 02 (failure/retry), and 03 (cancellation, priority). Necessary focused
concurrency/failure checks accompany the affected specs; no arbitrary total count.
Confirm seams before writing tests, as required by the planning/TDD skills.

## Scope boundaries

No frontend is required by this roadmap; end-to-end means HTTP through persistence,
publication and execution back to an observable HTTP result. UI ideas remain in
their backlog. DLQ, aging, post-publication PENDING repair, policy/admin controls
and maintenance-progress monitoring remain deferred. Q3 is not a blocker.

The previously recorded two-day budget is historical; current available time has
not been reconfirmed. Do not promise a delivery date from it.

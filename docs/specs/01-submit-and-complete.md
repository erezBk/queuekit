# Spec 01 — Submit and complete a job

Status: implemented and verified on 2026-12-03. User accepted D1–D9 and the
proposed behavioral verification seams, acknowledging incremental-release limits.
Historical proposal wording below is superseded by this acceptance and the concrete
protocol record added below; lifecycle/API requirements remain binding.

## Outcome

Start the API, worker and maintenance processes against real PostgreSQL and RabbitMQ,
submit an immediate mock email job over HTTP, and retrieve its successful result.
The journey must preserve durable submission, concurrent idempotency, atomic claim
ownership and safe handling of duplicate delivery and uncertain commits.

## Baseline and authoritative contracts

- [Spec 00 evidence](00-environment-readiness.md) and [selected tooling](00-tooling.md):
  verified image, dependency lock, Compose dependencies and disposable smoke checks.
  Existing API/worker modules are placeholders; no application schema exists.
- [System design](../system-design.md): responsibilities, transitions, atomic
  operations, ownership and outage invariants.
- [API contract](../design-questions/09-api-contract.md): exact validation,
  submission comparison, Job responses, HTTP errors and dependency-free liveness.
- [Schema topic](../design-questions/08-database-schema.md): accepted S1–S11 layout,
  S12 immutable original schedule and S13 indexes. Historical proposals in that
  document are superseded by its later agreements.
- [Queue responsibility](../design-questions/01-job-source-of-truth.md),
  [ownership](../design-questions/02-worker-crash-recovery.md),
  [attempt accounting](../design-questions/03-retry-policy.md), and
  [priority/queue contracts](../design-questions/06-queue-technology.md).
- [Open register](../open-design-questions.md): Q1/Q4 mechanics remain relevant;
  Q3 delivery-loss repair is explicitly deferred.

Existing code does not override these contracts. Surface contradictions before
implementation; do not silently settle them in SQL or tests.

## Scope

- Application migrations and repeatable migration startup using Yoyo/direct SQL.
  Install the accepted four-table layout and starting indexes together, including
  fields needed by later milestones; this does not implement those later features.
- Separate runnable API, worker and maintenance roles using the shared image.
  Maintenance runs the outbox publisher in this milestone.
- `POST /jobs`, `GET /jobs/{id}`, `GET /health/live` for the supported journey.
- Immediate email submission, validation, durable idempotency and atomic job/outbox
  creation; authoritative retrieval using the shared Job response.
- Confirmed persistent publication, capacity-gated receiving, conditional claims,
  attempt insertion, lease renewal and conditional successful finalization.
- Mock email: asynchronous 1–3 second delay, then a generated `message_id`; no
  outbound email or network action. Non-batch progress is null.
- Minimal contextual logs and safe basic shutdown sufficient for this journey.

Scheduling, failing handlers, automatic/manual retry belong to spec 02; listing,
API cancellation and priority demonstration to spec 03; expired-lease recovery and
complete outage/shutdown verification to spec 04; reports/batches to spec 05;
worker presence/statistical health completion to spec 06. Do not expose placeholder
success for these routes. No frontend, DLQ, aging or PENDING delivery-loss repair.

## Acceptance criteria

1. **Reproducible startup.** On isolated empty application storage, migrations finish
   before role startup. A second migration run is safe. All roles start using the
   spec 00 locked image/configuration; migration failure prevents application startup.
   Dependency waits and shutdown have finite bounds with useful diagnostics.
2. **Durable submission.** A valid immediate email request returns `201`, a full Job
   and `Location: /jobs/{id}` only after confirmed commit of both job and outbox
   intent. Defaults are priority 1, attempts 0, stored max_attempts 3 and retry_cycle
   1. Initial status is pending, although the response may observe later execution.
   Omitted/null schedules are equivalent; explicit past schedules remain stored as
   original input. Eligibility uses DB time. No client budget override is accepted.
3. **Validation.** Apply the agreed strict request fields, EmailStr, nonempty
   subject, string body, priority 1–3, aware timestamp/microsecond precision and
   Idempotency-Key constraints. Validate before key lookup. Invalid JSON, fields,
   types, key or UUID return the agreed `422` envelope without creating work.
4. **Idempotency.** Matching retained keys return `200` and the current existing
   Job, including after completion. Different validated original input returns
   `409 idempotency_conflict` with no mutation. Concurrent matching requests create
   one logical job and one initial intent; mixed inputs produce one winner and
   conflicts. No key means independent jobs. Preserve lifetime bindings and agreed
   JSON comparison rules, including boolean/number distinction and UTC schedule
   normalization; never compare mutable available_at as original input.
5. **Retrieval/errors.** GET returns the current Job or `404 job_not_found`, with
   nullable fields present and no ownership/outbox fields or updated_at. Persistence
   failures produce safe `503`; unexpected errors produce safe `500`. Uncertain
   submission explicitly warns of possible commit and directs same-key retry.
6. **Broker independence.** While RabbitMQ is unavailable, the API can still durably
   accept work if PostgreSQL is available. The intent remains outstanding and is
   retried after reconnection. Publication failure cannot mark it published.
7. **Publication safety.** Publish the job-ID prompt persistently and mandatorily to
   the configured durable shared quorum queue with priority 1–3. Mark published
   only after positive confirmation and verified intended routing. Negative,
   returned, timed-out or uncertain sends retain retryable intent. A crash between
   send and DB marking may duplicate prompts. Selection uses priority DESC, intent
   creation time ASC, stable intent ID before LIMIT. No exactly-once claim is made.
8. **Atomic claim.** Only an eligible pending job with remaining stored budget can
   be claimed. One transaction changes it to processing, installs a fresh token and
   lease, increments attempts and inserts the matching attempt with worker identity,
   cycle and attempt number. Set current-cycle started_at on its first claim and
   clear error. Rejected/rolled-back claims consume no attempt. Concurrent workers
   cannot both acquire the same pending job. Workers do not recheck available_at.
9. **Delivery disposition.** Receive only while idle, with one unresolved delivery
   and no waiting buffer. Acknowledge a confirmed own claim before handler execution;
   bounded acknowledgement failure follows the existing retry-once-where-safe rule
   and does not invalidate valid ownership. Authoritatively confirmed processing,
   scheduled, terminal or missing jobs follow Q1 without execution/attempt charge.
   A rejected claim alone is insufficient classification. DB errors preserve
   unresolved delivery recoverability and pause new receives.
10. **Uncertain claim.** Retain the attempted token across reconciliation. Execute
    only after authoritative confirmation of processing, that token and a valid
    lease. Do not charge an already committed claim again. Confirmed pending permits
    a fresh conditional claim with a fresh token; unresolved state permits neither
    execution nor acknowledgement. Verification must serialize correctly with a
    still-running original transaction rather than mistake an old view for rollback.
11. **Ownership/finalization.** Renew a 30-second lease every 10 seconds by default.
    Every renewal/finalization checks processing, token and unexpired ownership.
    Successful completion atomically saves the email result, sets terminal time,
    clears active ownership and finalizes the matching attempt as completed with
    outcome_recorded_at. Stale/expired tokens cannot mutate either record or revive
    a lease. An uncertain finalization is reconciled without rerunning the handler.
12. **Safe interruption.** On loss of established ownership, stop local handler
    progression/finalization. Bound DB operations and outage waiting; reconnect alone
    does not authorize resume. On shutdown, stop receiving and allow the current
    mock email to finish while renewing its lease within the configured drain bound.
    At the bound stop local work safely; never fabricate success or release a claim
    as pending without the future recovery protocol. Returned unresolved deliveries
    remain recoverable. A crashed/abandoned processing job can remain stranded until
    spec 04; this is an explicit interim availability limitation.
13. **Liveness.** `GET /health/live` returns `200 {"status":"alive"}` without DB or
    broker access, including while dependencies are unavailable. It is not readiness
    or the deferred diagnostic `/health` endpoint.

## Accepted implementation decisions

The user explicitly accepted D1–D9 and the proposed seams on 2026-12-03. The
table preserves alternatives and review conditions; the concrete protocol record
below supplies the implemented details. Acceptance was not inferred from silence.

| ID | Recommendation | Alternative and cost | Review/completion condition |
| --- | --- | --- | --- |
| D1 | Temporarily support email plus omitted/null/past schedules only; explicitly reject unsupported types/future schedules before persistence | Accepting all types would require moving scheduler/other handlers into this milestone; silently storing them strands accepted work | Agree exact temporary error code/status and validation order. Keep final API contract intact and document this incomplete release |
| D2 | READ COMMITTED transactions, row-level serialization and a DB wall-clock sample after acquiring the relevant lock for lease decisions | Transaction-start time can be stale after lock waits; stronger isolation adds abort/retry paths | Specify clock expressions, lock order, deadlines and reconciliation serialization for every spec 01 mutation |
| D3 | Existing S12 proposal: unique-key INSERT ON CONFLICT DO NOTHING, then a separate fresh SELECT/validated comparison; insert outbox only for a newly inserted job in that transaction | Preflight lookup alone races; upsert risks unwanted mutation; fingerprint adds schema/comparison complexity | Confirm concurrent winner/rollback handling, nullable keys and exact JSON numeric comparison. The earlier SQL proposal is still unaccepted |
| D4 | One publisher, small ordered selection, bounded sends, mark only after confirmation; retry outstanding rows without adding publisher lease columns | Holding SQL locks over broker I/O increases contention; multiple publishers need additional coordination | Define transaction boundaries, batch size, retries and uncertain marking. Prevent a permanently failing send from causing a hot loop |
| D5 | Idle-gated pull receive with no prefetched waiting jobs; explicit recovery of unresolved delivery on channel/connection loss | Continuous push consumer can reserve waiting work and weaken priority scope | Verify the selected client’s exact receive, timeout, ack and reconnect behavior with real RabbitMQ; no blind automatic replay of delivery tags |
| D6 | Pre-generate claim token; serialize reconciliation against original mutation and inspect committed ownership through the persistence boundary | Repeating a read without serialization may observe pending while the original claim is still in flight | Define outcomes for own valid claim, other owner, expired own claim, pending, terminal, missing and unresolved; define completion verification too |
| D7 | Finite DB/broker operations, conservative monotonic local lease budget, bounded cooperative outage pause and drain | Unbounded waits can continue beyond ownership or hang shutdown; immediate abandonment sacrifices healthy completion | Select settings/defaults and clock safety margin. Lease validity wins over any longer configured timeout; no late lease revival |
| D8 | Enforce accepted schema constraints/indexes; retain jobs/workers/history without cleanup in this milestone | Deletion introduces unresolved FK/retention policy; extra indexes add write cost without evidence | Specify remaining cross-field checks/FKs and UUID generation without adding an unapproved retention policy; worker identity must support attempt insertion |
| D9 | Agree a finite request-body ceiling before adding one; retain existing field constraints | An arbitrary new ceiling changes accepted input behavior; unlimited bodies have resource costs | Record the chosen limit/error contract or explicitly accept an interim limit gap; do not silently invent string ceilings |

Driver-specific SQL and client method details must be verified against the pinned
versions during implementation. This draft selects no new versions or libraries.

## Accepted behavioral verification

HTTP, production persistence and transport seams below were explicitly accepted.
Keep the existing six assignment test areas; this milestone covers submission/retrieval, completion and
idempotency, plus the necessary focused safety checks below.

| Proposed seam | Real dependencies and controls | Behaviors covered | Gaps |
| --- | --- | --- | --- |
| Public HTTP with separate real API/worker/maintenance processes | Real PostgreSQL/RabbitMQ; isolated project/storage/queue; start/stop roles and dependencies; bounded polling | New/replayed/conflicting/invalid requests; email completion; retrieval; liveness; concurrent keys; broker outage then delivery | Cannot reliably force every transaction interleaving or ambiguous commit; does not prove later recovery |
| Public persistence operations used by production callers | Real PostgreSQL, independent connections, transaction barriers and controlled connection faults; agree operation contracts before tests | Job/intent atomicity, concurrent claims and key arbitration, attempt accounting, stale/expired renewal/finalization, serialized uncertain-write outcomes | Does not prove HTTP serialization, broker delivery or process supervision |
| Public transport operations used by publisher/worker, if process harness cannot cover them | Real selected broker/client; controlled backlog, duplicate publication, channel faults and bounded receives | Routing/confirmation failure, unresolved-delivery redelivery, idle receive capacity, duplicate-safe claim/ack integration | No HA/performance claim or full priority demonstration; transport alone cannot prove SQL ownership |

Use normal 1–3 second mock email timing in at least one full-process completion
check. Where a race requires it, substitute only mock-action timing/outcome or time
sources through explicit boundary controls; do not mock internal collaborators or
replace real DB/broker with in-memory fakes. Do not advance application time while
leaving the authoritative DB clock unchanged. Lease-bound tests may use explicitly
configured shorter safe intervals with real bounded waits.

For ambiguous commits, specify a deterministic fault/barrier that actually exercises
an unresolved original transaction and eventual reconciliation. An exception stub
alone is insufficient evidence. Assertions use the chosen public seam; persistence
invariants are observed through its agreed contract, not hidden HTTP-test SQL probes.

Run application checks in isolated Compose resources using the locked environment,
with finite test deadlines and cleanup of only owned resources. Record exact commands
when the harness exists. CI, if added, runs the same isolated suite; no CI platform
or pipeline is introduced by this spec. Spec 00 probes remain environment evidence,
not substitutes for lifecycle checks.

## Suggested implementation sequence after review

1. Resolve D1 and persistence decisions needed for submission, then confirm its
   public HTTP/persistence test seams. Add migrations and a runnable API through
   one test-first submission/retrieval journey with worker stopped.
2. Add key replay/conflict/concurrency and submission uncertainty checks through
   the confirmed seams; verify job/outbox atomicity and broker-independent acceptance.
3. Resolve transport decisions and add maintenance publication plus the idle worker.
   Prove conditional claim/attempt behavior and one successful mock email journey.
4. Add renewal, stale-owner rejection, duplicate disposition and uncertain-claim/
   completion reconciliation; settle bounded outage/drain settings before using them.
5. Verify basic shutdown and dependency interruption, review against later milestone
   invariants, then record commands/results/limitations and reconcile documentation.

Develop one behavioral test and its implementation at a time. Do not implement the
later scheduler/retry/recovery routes to make this milestone appear complete.

## Reproducible demonstration to deliver

The implementation must document exact migration/start/stop commands and then show:

1. Start dependencies, migrate and start the three roles; check `/health/live`.
2. POST `/jobs` with `Idempotency-Key: spec01-demo` and
   `{"type":"email","payload":{"to":"user@example.com","subject":"Hello","body":"Welcome"}}`.
3. Capture its ID/Location and poll GET within a finite deadline until completed.
   Observe attempts 1, retry_cycle 1, max_attempts 3, non-null message_id,
   null error/progress and populated started_at/finished_at.
4. Repeat the same request/key: observe 200 and the same completed job. Change
   subject with the same key: observe 409 and unchanged original work.
5. With the broker stopped but API/DB running, submit under a new key; restore the
   broker and observe completion from retained intent without resubmission.
6. Shut down cleanly and rerun against isolated fresh storage. Preserve ordinary
   development volumes; never use global queue/volume deletion as test cleanup.

## Completion evidence and limitations

Verified 2026-12-03 on branch `impl/spec-1`, based on commit `8cc2143` plus this
implementation. Fresh image/source snapshots were exercised without bind mounts.
Final tested application image: `sha256:d069c7f8d3e8055b987b439849c87242e4a7d27dd846793f63173f54eab6f72c`.
The implementation commit containing this evidence is the reproducible source
revision; no dependency pins changed.

Commands and observed results:

- `python3 scripts/check-spec01.py`: PASS on isolated project
  `queuekit-spec01-8c507f0e0be6` (30 tests), then on a second fresh project
  `queuekit-spec01-72797700f138` (33 passed in 35.74s). After the final independent
  lease-watchdog review, `queuekit-spec01-fdc79a75197f` passed the complete suite
  again: **33 passed in 34.78s**, all demonstration gates and owned cleanup.
  Each successful run built the locked image, applied migrations twice and passed container
  Ruff checks. The final run separates test storage from demo storage.
- Both runs passed all-role startup, the normal-delay email journey, 200 completed
  replay, 409 changed-input conflict, broker stop/durable acceptance/reconnect and
  completion without resubmission, dependency-free liveness with both dependencies
  stopped, safe 503 persistence failure, bounded shutdown, and failed-migration
  prevention of API startup. Each removed only its own random volumes/image.
- `COMPOSE_PROJECT_NAME=queuekit-spec01-check sh scripts/check-environment.sh`:
  PASS corrected migration apply/record/rollback, SQL commit/rollback/restart,
  broker mandatory confirm/ack/priority and retained-message restart persistence.
- Host `ruff check .`, `ruff format --check .` and `git diff --check`: PASS.

Acceptance coverage:

| Criteria | Evidence |
| --- | --- |
| 1 | Fresh locked-image runs, repeated migrations and injected migration exit 7 blocking API startup |
| 2–5 | HTTP full Job/default/null/error contract, validation-before-key lookup, schedule normalization/original input, concurrent matching/mixed keys, keyless independence, completed replay; real intent-insert failure rolls back job/key too |
| 6–7 | Real composed broker outage/reconnect completes retained work; ordered full-candidate selection before LIMIT; persistent mandatory confirmation; missing-route send raises without positive confirmation |
| 8–10 | Competing real DB claims yield one attempt; rollback consumes none; nonpending/missing classification; pending ignores mutable available_at; unresolved transport delivery redelivers; uncertain claim uses real in-flight COMMIT barrier and serialized reconciliation |
| 11–12 | Wrong/expired-owner rejection; post-lock wall-clock sample after expiry; atomic matching attempt completion; real ambiguous completion reconciles original result; short lease renews through drain; blocked renewal and short drain abandon safely |
| 13 | HTTP liveness works with invalid DB connection settings and with both composed dependencies stopped |

Spec and engineering review covered all changed/new source, SQL, Compose, test and
record files. No material known implementation defect remains in this slice.
Tests do not enumerate every broker nack/timeout/partition timing, implement spec 04
recovery, establish full priority behavior, or prove HA/performance/exactly-once
external effects. Those limits are distinct from the exercised real transaction
ambiguity. No full-system completion or diagnostic-health guarantee is claimed.

Interim limits must remain explicit: only the supported email journey, no automatic
recovery of stranded processing jobs, no diagnostic health/presence guarantee,
no exactly-once external effects, no post-publication PENDING repair and no HA.
A complete success path without ownership/uncertainty safeguards does not close spec 01.


## Implementation authorization and concrete protocols (2026-12-03)

User accepted all recommendations and verification seams and requested implementation.
D1 follows the API-topic temporary-scope proposal. D2/D6: READ COMMITTED;
job-row SELECT FOR UPDATE serializes claims, renewal, completion and reconciliation;
sample clock_timestamp() after acquiring the row lock. Reconciliation uses a fresh
connection and the same lock, so an in-flight mutation must finish before inspection.
No deletion initially. Operations lock job before matching attempt; submission uses
unique-key arbitration as D3, separate fresh SELECT and JSONB equality. UUID4 IDs.
D4: one maintenance publisher, up to 20 ordered intents, no SQL locks across broker
I/O, positive mandatory confirmation before marking; any failure backs off 1 second.
No HA publisher coordination is promised. D5: non-robust connection, basic.get only
when idle; close uncertain channels rather than replay delivery tags. Ack is bounded;
the selected client cannot prove an ack write was unsent after failure, so no
blind retry is performed; bounded close restores unresolved-delivery recoverability.
D7: DB operation 5s, statement/lock 3s, broker 5s, reconnect 1s, outage wait 10s,
lease 30s, heartbeat 10s, local safety margin 1s, shutdown drain 15s by default.
Local monotonic lease budget starts before the granting operation; DB TTL also caps
it. An independent watchdog stops local work at that budget even if Psycopg
cancellation cleanup adds up to ten bounded seconds after the operation deadline. Ownership deadlines override operation/outage/drain budgets. Configuration must
preserve heartbeat < lease - margin. D8: accepted six indexes and four tables,
restricting FKs including attempt worker identity; ownership pairs, terminal timestamp,
result and attempt-outcome pairing checks. No cleanup/cascades or retention policy.
D9: accept interim absence of a general request-body ceiling; no new string ceilings.

Confirmed production persistence interface: submit/get; register_worker; claim and
reconcile_claim; renew/complete and reconcile_completion; pending_intents and
mark_published. Claim outcomes explicitly distinguish own valid ownership, pending,
other/expired processing, terminal/scheduled, missing and budget exhausted. Public
inspect(job_id) exposes a diagnostic lifecycle snapshot including attempt/intent
history for persistence callers/tests, never HTTP clients. Tests use real PostgreSQL
and broker; raw driver connections are fault/barrier controls only, not assertion
side channels. HTTP uses separate roles; transport checks use the production Broker
interface. No internal mocks or in-memory dependency substitutes.

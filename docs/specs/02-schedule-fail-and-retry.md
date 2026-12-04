# Spec 02 — Schedule, fail, and retry

Status: implemented and verified on 2026-12-03. User requested this spec and
explicitly accepted D1–D6 and the proposed verification seams/controls. No later
milestone implementation is authorized.

## Outcome and baseline

Submit a future email or webhook job and observe it waiting until eligible. Run a
mock webhook that fails, waits through persisted exponential backoff, then succeeds
or exhausts its stored budget. Start exactly one fresh retry cycle with a guarded
manual request, preserving the previous attempt history.

Sources of authority:

- [Spec 01 evidence and concrete protocols](01-submit-and-complete.md): real-service
  baseline, Store/Broker interfaces, locks, leases, uncertainty and bounded drain.
- [System design](../system-design.md): database authority, transitions and invariants.
- [Retry policy](../design-questions/03-retry-policy.md): committed-claim accounting,
  30s/60s defaults, history, summary resets and guarded cycles.
- [API contract](../design-questions/09-api-contract.md): validation, webhook models,
  full Job response, retry route and error envelopes.
- [Schema](../design-questions/08-database-schema.md) and
  [open register Q1/Q2/Q4](../open-design-questions.md): scheduling/outbox ownership
  and duplicate/uncertain-write handling. Later agreements supersede historical
  statements that schema, HTTP or spec 01 protocols remain open.

The spec 01 baseline already had all four tables and scheduling/attempt indexes, but rejected
future schedules and non-email submissions, ran only an outbox publisher in
maintenance, and executed only successful email actions. Spec 02 reuses that schema
without a migration.

## Scope and boundaries

Include scheduled email/webhook submission, immediate webhook submission, the
shared due-job scheduler, mock webhook success/failure, ownership-checked failure
finalization, exponential backoff/exhaustion and `POST /jobs/{id}/retry`.
Keep existing email/idempotency/lease/transport behavior working. Remove temporary
unsupported-schedule errors for supported types; report/batch remain explicitly
unsupported until spec 05. Validation still precedes key arbitration; replay compares
immutable requested schedule even after scheduler/retry changes available_at.

No listing/cancellation/priority demonstration (spec 03), expired-lease recovery or
full outage matrix (spec 04), report/batch execution (spec 05), diagnostic health or
worker presence (spec 06). Preserve batch reset invariants in the retry operation
without exposing batch submissions early. No frontend, broker delayed-message
plugin, DLQ, jitter, retry boost, aging or PENDING delivery-loss repair. A worker
crash or unresolved finalization can still strand PROCESSING until spec 04.

## Acceptance criteria

1. **Scheduled submission.** For supported types, compare the validated schedule
   against DB wall time inside submission. Future input creates SCHEDULED without
   outbox intent; omitted/null/past input creates PENDING with one intent atomically.
   Preserve requested_scheduled_at, original input comparison, stored max_attempts,
   defaults and existing 201/200/409/422/503 behavior. Matching-key replay creates
   no new job/intent, including after a schedule becomes due or a retry cycle changes.
2. **Eligibility.** A scheduler makes only due SCHEDULED rows PENDING and inserts
   one fresh intent per successful transition in the same transaction. Never
   publish directly from that transaction. Rollback changes neither state nor intent.
   Concurrent/repeated scans cannot create two intents for the same transition;
   later scheduling episodes may legitimately produce additional intents.
   Initial scheduling consumes no attempts and sets no started_at/finished_at.
3. **Durability and isolation.** Maintenance restart resumes due work from durable
   rows. Broker outage cannot prevent DB-only promotion; publication resumes through
   the existing outbox. Future rows remain scheduled. Workers continue to claim
   only PENDING; old/duplicate SCHEDULED prompts are retired using Q1 because the
   durable scheduler path supplies future delivery. No worker-side delay or budget charge.
4. **Webhook action.** Accept the existing HttpUrl/data object model. Perform no
   outbound HTTP request. Default action sleeps 1–2 seconds, independently succeeds
   with probability 0.8 or reports simulated failure with probability 0.2.
   Success returns {"status_code":200}; failure uses safe Job.error
   {"code":"simulated_failure","message":"Mock webhook failed."}.
   Non-batch progress remains null. Do not use statistical assertions for correctness.
5. **Failure transaction.** Only the unexpired current PROCESSING owner can finalize
   failure. Lock job before sampling DB wall time, then finalize its unresolved
   token-matched attempt as failed with error/outcome_recorded_at and change the job
   atomically. Clear ownership, leave attempts unchanged and preserve started_at.
   Missing/mismatched attempt is an invariant error and rolls back both writes.
   Wrong/expired tokens and repeated finalization cannot modify history or state.
6. **Automatic backoff.** With budget remaining, failure sets SCHEDULED and
   available_at = recorded transition time + base_delay * 2^(attempts-1).
   Defaults give 30s after attempt 1 and 60s after attempt 2. Keep error while
   SCHEDULED/PENDING, result null and finished_at null; create no outbox until due
   promotion. Next committed claim clears current error and charges one attempt.
   Automatic retry preserves cycle, stored budget, identity, priority and checkpoint.
7. **Exhaustion.** At attempts == max_attempts, failure sets FAILED and finished_at
   to the same recorded transition time as the attempt outcome. Preserve final
   error, clear ownership, leave result null, and schedule/publish no automatic retry.
   Default budget is three total committed claims per cycle, not three retries.
8. **Manual retry.** `POST /jobs/{id}/retry` requires a strict body containing integer
   expected_retry_cycle >= 1. Atomically require FAILED and matching cycle, increment
   cycle, reset attempts to 0, make immediately PENDING and create one fresh intent.
   Clear result/error/started_at/finished_at/ownership; reset batch checkpoint when
   applicable. Preserve ID/type/payload/priority/created_at/requested_scheduled_at,
   stored max_attempts, idempotency binding and historical attempts. No claim is
   charged by the request. Return 200 full Job after acknowledged commit.
9. **Conflicts and errors.** Missing job =>404 job_not_found; malformed UUID/body
   =>422 validation_error. Known stale/ineligible request =>409 retry_conflict with
   current_status/current_retry_cycle. Concurrent requests targeting one failed
   cycle yield one accepted transition; a delayed repeat targeting cycle 1 cannot
   authorize cycle 3 after cycle 2 fails. Broker outage alone does not reject a
   committed retry. DB unavailable/unconfirmed =>503, safe errors, no false success.
10. **Uncertain mutations.** Never rerun a handler to resolve failure commit
    ambiguity. Reconcile on a fresh READ COMMITTED connection, locking the job
    before reading matching attempt history so an in-flight write finishes first.
    A finalized matching attempt proves the outcome even if scheduler/another
    worker/manual retry has since advanced the job. Only confirmed still-valid
    ownership with unresolved attempt permits retrying the same failure write.
    Loss/expiry stops local work. Scheduler retries rescan current durable state.
    Manual requests always retain the original expected cycle when retried; never
    silently refresh it or replay a prior successful response.
11. **Supervision and ownership.** Run scheduler and publisher as independent tasks
    within the existing single maintenance role. Bound DB work, waits and shutdown.
    Broker reconnection must not block scheduler progress. Unexpected task exit is
    visible and fails the role; expected dependency failures retry with bounded
    pauses. Worker heartbeat/watchdog/drain apply equally to webhook and failure
    finalization. Cancellation, lease loss and infrastructure faults must not be
    mislabeled as simulated webhook failure or consume a second attempt.

## Accepted implementation decisions

D1–D6 were explicitly accepted for implementation on 2026-12-03; the table preserves
the recommendations, alternatives and accepted costs.

| ID | Recommendation and reason | Alternative / accepted cost if approved |
| --- | --- | --- |
| D1 | Poll due work every configurable 1s; process up to 20 rows per transaction ordered available_at ASC, id ASC with FOR UPDATE SKIP LOCKED. After locking, sample clock_timestamp() and recheck status/due time before transition. Reuse existing due index and job-first lock order. | One-row transactions are simpler but add round trips; a single unbounded update holds more locks. Bounded batches may delay later work; eligibility is an earliest time, no latency SLA. Scheduler selection does not redefine outbox/queue priority. |
| D2 | Retain READ COMMITTED and existing Store transaction boundaries. Add coherent due-promotion, failure/failure-reconciliation and guarded manual-retry operations, keeping SQL out of API/worker/maintenance. Reuse inspect for history/intent evidence. Exact names are implementation details. | Inline SQL duplicates concurrency rules. No generic workflow engine or schema expansion is needed for these transitions. |
| D3 | Configurable finite positive retry_base_seconds default 30; multiplier fixed 2, no jitter. Validate representable computed deadlines before startup for the configured new-job budget, and fail safely without partial writes if a persisted budget cannot be represented. | Separate per-attempt delays complicate exponential policy; silent clipping changes agreed timing. Existing jobs retain their budget but use current delay configuration for future failures; no per-job timing snapshot is proposed. |
| D4 | Distinguish a typed expected mock-action failure from cancellation, lost ownership, DB and programming faults. Retain success/failure locally through finalization reconciliation using the existing lease watchdog. | Broad exception-to-retry conversion hides defects and turns outages into business outcomes. Unexpected errors remain visible and may leave PROCESSING for later recovery. |
| D5 | Use explicit worker startup test injection for deterministic mock outcomes, keyed by job ID, retry cycle and committed attempt number. Production entry points keep random 80/20 behavior; no new API fields, magic payload values or public control endpoint. Keep real 1–2s action delays; shorten only configured retry base/polling for fast checks. | Seeds couple checks to process order; process-wide always-fail configuration cannot independently control concurrent jobs. A small action-boundary injection adds harness plumbing but preserves normal runtime behavior. |
| D6 | On ambiguous manual-retry commit return 503 with possible-commit guidance: GET current Job, and if resending retain the same expected cycle. Do not infer success from a later cycle or silently authorize another cycle. | A command receipt/idempotency table could replay success, but adds unagreed storage/API semantics. Existing guarded conflict behavior deliberately does not replay prior success. |

## Accepted behavioral verification and controls

Spec 01 accepted the public HTTP, production Store and Broker seams. Reuse those
interfaces and fresh owned PostgreSQL/RabbitMQ resources. The user explicitly confirmed this milestone's additional operations, scenarios and
deterministic action control before tests were written.

| Seam | Evidence proposed | Real dependencies and controls | Limits |
| --- | --- | --- | --- |
| HTTP + separate real role processes | Future email/webhook waiting and eventual completion; fail-then-success; three failures then FAILED; manual cycle success; validation/conflicts/concurrent requests; immutable-key replay after scheduling/retry; broker-down durable promotion/retry and eventual publication | Real API/DB/broker/worker/maintenance. Inject only mock action outcome at worker startup; shorter positive backoff/poll interval; bounded polling. Pause worker when a stable pending snapshot is needed. | Polling may miss transient states; cannot prove exact SQL interleavings or internal history. |
| Production Store against real PostgreSQL | Due boundary and repeated/concurrent promotions; rollback atomicity; recorded 30s/60s deadlines; stale/expired failure rejection; attempt/history and error/timestamp preservation; competing manual retry/reset and budget preservation | Existing inspect contract and public operations. Use DB barriers/controlled fixtures only for setup. Sample real DB time; future dates far enough away or lock barriers establish pre-due cases. Do not replace only Python time while DB owns eligibility. | Does not prove publication/whole-process behavior. No new history HTTP endpoint. |
| Store uncertainty using existing real wire fault harness | COMMIT reply loss while original transaction is blocked for failure, scheduler promotion and manual retry; serialize verification/retry, preserve one transition/history/intent, no action rerun or extra cycle | Real PostgreSQL proxy/deferred-trigger barriers from spec 01; assertions through Store/inspect. Include rollback versus committed outcomes where they change retry behavior. | Finite fault scenarios, not all partitions or exactly-once external actions. |

Use independent literal expectations for attempt 1 =>30s and attempt 2 =>60s,
checking available_at relative to persisted attempt outcome time. Fast process tests
use a shorter configured base without changing the formula; verify defaults at the
persistence seam. Keep a not-yet-due boundary assertion alongside eventual execution.
Assert successful externally observable state rather than collaborator call order.
No new broker seam is expected: existing transport protocol is unchanged; retain its
regression coverage. Reuse the fresh-project verification script pattern, extending
it or adding a focused spec 02 command without dropping spec 01 regressions. Record
the exact runnable command during implementation. No CI service exists; the same
container command must be usable in CI without introducing a platform requirement.

## End-to-end delivery sequence

The approved sequence is one behavioral test and vertical slice at a time:

1. Future email submission through due promotion/outbox to real completion; add
   scheduler supervision and atomic/boundary/concurrent-promotion evidence.
2. Immediate webhook success, then one controlled failure through persisted
   backoff to successful completion; protect ownership/history and ambiguity.
3. Exhaust the stored budget; demonstrate no fourth automatic claim and preserved
   error/timestamps, including defaults and shorter demonstration settings.
4. Guarded manual retry through a fresh successful cycle; add competing/stale
   requests, reset/history/budget evidence and commit uncertainty.
5. Reconcile docs and run fresh full regression plus composed demonstration.
   Review later specs for compatibility; commit the completed milestone with evidence.

## Reproducible demonstration and completion gate

The implementation must supply a disposable Compose harness with isolated database,
queue and volumes, building the locked image and running migrations before roles.
Its documented command must perform these journeys with bounded waits:

- Submit future email, GET scheduled with attempts 0 before due, then completed.
- Submit webhook controlled to fail once: observe recorded waiting error, then
  completion with attempts 2, retry_cycle 1, error null and status_code 200.
- Submit webhook controlled to fail all three attempts: observe FAILED, attempts 3,
  finished_at/error set, and no new automatic cycle after another scheduler scan.
- POST retry with expected_retry_cycle 1, complete in cycle 2, then repeat the old
  command and receive 409. Retrieve the same job ID and preserve original key replay.
- Stop broker while due work is promoted/manual retry is accepted, restore it and
  observe eventual execution; clean up only owned disposable resources.

A short demo may configure shorter backoff; label those values and separately
record default 30s/60s persistence evidence. Do not claim random production traffic
was deterministically demonstrated by outcome injection.

Completion requires approved recommendations/test controls, reviewed code, fresh
passing spec 01+02 checks, exact commands/results and commit identity, updated
README/test instructions, DECISIONS/AI_USAGE and synchronized design/topic/register
records. Record residual crash/recovery and later-type limitations explicitly.

## Concrete production interfaces

In addition to spec 01's operations, Store now exposes:

- `promote_due(limit=20) -> int`: bounded locked due scan and atomic pending/intent;
  returns only after commit acknowledgement. On ambiguity rescan durable state.
- `fail(job_id, token, error) -> bool`: unexpired ownership-checked failure history
  and job transition; false for stale/noneligible ownership, invariant error for a
  missing/mismatched unresolved attempt. Overflow rolls back rather than clipping.
- `reconcile_failure(job_id, token) -> "failed" | "owned" | "lost"`: fresh job lock
  then history, with matching unresolved history required for an owned retry.
- `retry(job_id, expected_retry_cycle) -> Job`: serialized guarded reset/intent,
  404/409 rejection where known, uncertain persistence propagated to HTTP 503.

Worker action injection is an optional constructor argument used only by the test
entry point. Production startup keeps random 80/20 behavior. Config adds
QUEUEKIT_SCHEDULER_INTERVAL=1 and QUEUEKIT_RETRY_BASE_SECONDS=30; batch limit 20,
multiplier 2 and no jitter are fixed. Candidate scans use stable statement time to
support the due index; the post-lock wall sample rechecks transition eligibility.

## Completion evidence and limitations

Final reviewed command (host Python 3.11+ and Docker/Compose only):

```sh
python3 scripts/check-spec02.py
```

Exit 0 in fresh project `queuekit-spec02-19f0c1c3db08`, built from the locked image
without bind mounts. Migrations applied/replayed before roles; separate disposable
test database. **53 tests passed in 76.49s**; Ruff check and format check passed.
The baseline spec 01 demonstrations also passed. The intentional migration exit 7
proved startup gating; it is not a failed test. Commit identity is supplied in the
implementation handoff and available from Git history for this spec.

| Criteria | Verified evidence |
| --- | --- |
| 1–3: scheduled submission, due eligibility, durability/isolation | Store future email/webhook boundary and concurrent scans; atomic intent rollback; HTTP scheduled completion; broker-down Compose promotion after maintenance restart, then restored execution |
| 4: mock webhook | Separate real worker with ID/cycle/attempt outcome injection only; real 1–2s sleeps, safe error and status_code 200; production random 80/20 path source-reviewed, no statistical assertions |
| 5–7: failure, backoff, exhaustion | Store wrong/expired/repeated owner rejection, post-lock expiry, missing/mismatched-attempt rollback, exact outcome-time +30s/+60s assertions, unchanged stored budget, final error/time/history; real-process three-claim exhaustion |
| 8–9: guarded retry/errors | Concurrent Store requests accept one new cycle, stale command after cycle 2 fails is rejected; checkpoint reset/history/identity/budget/key preservation; HTTP full response/strict validation/404/409/503; broker-down command acceptance |
| 10: uncertain mutations | Real COMMIT reply-loss proxy and deferred-lock barrier, committed and rolled-back cases for failure/promotion/retry; reconciliation waits and recognizes history after later retry; rescan/original-cycle requests do not duplicate intent/cycle |
| 11: ownership/supervision | HTTP webhook renewable failure drain and short cancellation drain; existing spec 01 lease/watchdog regressions; broker-outage/reconnect and independent scheduler demonstration; unexpected-exit supervision source-reviewed |

The composed demonstration used base 1s/poll 0.1s for speed; Store default-delay
tests explicitly ran with base 30s. It proved future email waiting/completion,
controlled fail-once success, three-claim exhaustion without another automatic cycle,
manual cycle 2 success, stale retry conflict, original-key replay, broker-down due
promotion/manual retry and eventual restored execution. Injected outcomes do not
claim a deterministic result from production random traffic.

The first fresh run exposed a narrowed-exception reconnect regression:
ChannelInvalidStateError is a RuntimeError outside AMQPException. Both worker and
publisher now retry that specific expected closed-channel condition. The next run
passed every application check but exposed detached one-off container cleanup;
the harness now stops/removes its exact owned worker in a context manager. Final
run cleanup passed, and independent Docker queries confirmed no owned containers,
network, volumes or verification image remained. The separate development test
project and the earlier run's leftover owned resources were also removed.

Reviewed implementation and all new/uncommitted files against spec and engineering
invariants; no schema/dependency change or deferred feature implementation. README,
configuration example, decision/AI records, retry/API topics, system design, open
register and resume pointer are synchronized. Local interview notes remain ignored.

Residual limitations: worker crash or unresolved finalization can strand PROCESSING
until spec 04 recovery. Listing/cancellation/priority demonstration, reports/batches
and diagnostic health/presence remain later milestones. Batch reset is verified via
a controlled persisted fixture, not an early submission/handler. No full outage
matrix, HA, load/latency SLA, PENDING delivery-loss repair or exactly-once external
effects claim. General request/string ceilings remain the accepted interim gap.

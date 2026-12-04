# Spec 03 — Inspect and control queued work

Status: implemented and freshly verified on 2026-12-03. The user explicitly
confirmed all D1–D5 recommendations and verification controls before implementation.

## Implementation authorization — 2026-12-03

The user explicitly confirmed all D1–D5 recommendations and the proposed
HTTP, PostgreSQL Store/wire-fault, RabbitMQ Broker and controlled-process
verification seams. Implementation is authorized. The recommendations below are accepted for this milestone.

## Outcome and baseline

List and filter persisted jobs, page through results, cancel work that has not
been claimed, and demonstrate that fresh selectable prompts favor higher priority
without interrupting an active job. Cancellation remains effective even when a
prompt was already published or the publisher sends it after cancellation.

Sources of authority:

- [Spec 02](02-schedule-fail-and-retry.md#completion-evidence-and-limitations):
  verified scheduling, webhook failure/backoff/exhaustion, guarded retry and controls.
  Baseline commit: `6428904` (`Implement spec 02 scheduling, failure backoff and guarded retry`).
  Recorded fresh verification: 53 tests, Ruff and composed demonstrations passed.
  These are prior evidence, not checks rerun while drafting this spec.
- [API contract](../design-questions/09-api-contract.md): exact listing, JobPage,
  cancellation and error contracts; [system design](../system-design.md): DB
  authority, state transitions, timestamps and conditional claims.
- [Priority decisions](../design-questions/05-priority.md) and
  [queue selection](../design-questions/06-queue-technology.md): outbox versus
  selectable-prompt scope, idle capacity, non-preemption and returned-message exception.
- [Schema](../design-questions/08-database-schema.md): accepted four-table schema
  and initial indexes; [open register](../open-design-questions.md): remaining
  limits, query plans and later recovery work.

At the spec 02 baseline, the API had submission, retrieval, retry and liveness,
but no listing or cancel routes. Store already orders outstanding intents by priority DESC, intent
created_at ASC, intent ID ASC before LIMIT. Broker preserves priority 1–3 and uses
idle-only basic.get; workers already retire confirmed nonpending prompts. Reuse
these mechanisms and verify their combined behavior rather than replacing them.

## Scope and boundaries

Include GET /jobs, POST /jobs/{id}/cancel, pagination/validation, cancellation
serialization against claiming and scheduling, safe cancellation error guidance,
and separate outbox/transport/process priority demonstrations. Preserve supported
immediate/scheduled email and webhook journeys, retries, idempotency and ownership.

Report/batch execution stays spec 05; expired-lease recovery and full outage/drain
verification stay spec 04; diagnostic health/presence and submission closure stay
spec 06. No frontend, queue purge, processing interruption, priority mutation,
aging, retry boost, custom redelivery selector, DLQ, cleanup or PENDING repair.
No schema/dependency change is assumed. General body/string ceilings remain an
explicit interim gap under D4 rather than an invented accepted limit.

## Acceptance criteria

1. **Listing contract.** GET /jobs returns 200 JobPage with full Job items,
   limit, offset and next_offset. Optional single status and type filters combine
   with AND. Accept all final-contract enum values, including report/batch filters
   even while their submission is unsupported. No matches gives items=[] and
   next_offset=null. Omit updated_at and ownership/outbox fields exactly as in GET.
2. **Pagination.** Defaults limit=20, offset=0; limit 1–100, offset >=0. Sort by
   created_at DESC,id DESC, independently of execution priority. Fetch limit+1
   matching rows in one statement, return at most limit; next_offset=offset+limit
   only if the extra row exists. No total query or stable cross-request snapshot.
   Concurrent inserts/state changes may shift page membership. Equal creation
   times still have deterministic UUID tie ordering.
3. **Validation and failures.** Invalid enum, malformed integer or out-of-range
   pagination =>422 validation_error in the existing issues envelope. Query
   integers are decimal text on HTTP, not strict JSON numeric values; do not
   accidentally reject ordinary ?limit=20. D1 defines duplicate/unknown
   query handling. Listing is read-only; persistence failures =>503, no empty-page
   fallback. Unexpected faults remain safe 500.
4. **Cancellation.** POST /jobs/{id}/cancel has no request body. Atomically change
   PENDING or SCHEDULED to CANCELLED and set finished_at from DB wall time sampled
   after locking the job. Return 200 full Job only after acknowledged commit.
   Already CANCELLED =>200 current Job with its original finished_at, no mutation.
   Missing =>404 job_not_found; malformed UUID =>422 validation_error; PROCESSING,
   COMPLETED or FAILED =>409 job_not_cancellable. Expired PROCESSING is still
   ineligible; cancel must not perform recovery. D2 defines remaining
   summary preservation and command-body validation.
5. **No execution side effects.** Cancellation creates no attempt/intent, consumes
   no budget and does not delete or finalize historical attempts. Preserve identity,
   immutable input, priority, retry cycle, budget, key binding and prior history.
   Matching keyed submission after cancellation returns that same cancelled job;
   different input still conflicts. No retry of a cancelled job via the FAILED-only
   retry endpoint. Existing broker outage must not prevent a DB-committed cancel.
6. **Claim race.** Claim and cancel serialize on the same job row. Cancel wins:
   claim cannot charge an attempt or authorize a handler. Claim wins: cancel gets
   409 and cannot stop or overwrite processing. Concurrent cancels all return the
   same terminal state/timestamp after the single committed transition. A rejected
   or rolled-back cancel leaves job/history/intents unchanged.
7. **Scheduler and stale prompts.** Cancellation of an initially scheduled job or
   scheduled automatic retry prevents later promotion. If promotion wins first,
   cancel may still change PENDING to CANCELLED unless claim wins next. Never
   recreate scheduled/pending work after cancellation. Existing or racing outbox
   publication may leave prompts; classify/ack them from authoritative CANCELLED
   state without execution, new attempt or requeue loop. No broker/DB transaction
   or outbox deletion is required to make cancellation correct.
8. **Uncertain cancellation.** DB unavailable/unconfirmed =>503 with cancellation
   specific possible-commit guidance: GET current job; resending cancel is safe.
   Do not emit the current generic POST submission/Idempotency-Key advice. Never
   report success from a failed commit acknowledgement. Repeating a committed
   cancellation returns its unchanged state/timestamp; after rollback a repeat
   evaluates current eligibility and can conflict if a worker has since claimed.
   Read failure is not proof that cancellation rolled back.
9. **Outbox priority.** From more candidates than the selection limit, select by
   job priority DESC, intent created_at ASC, stable intent ID ASC before LIMIT.
   Verify equal-priority ties and that an older low-priority candidate cannot hide
   a newer high-priority candidate beyond an arbitrary preselected batch. No
   global ordering over unpublished versus broker-visible work is promised.
10. **Fresh queue priority.** With no receives active, publish and positively
    confirm a mixed backlog in a fresh owned queue, then select through Broker.
    All available priority-3 fresh prompts precede priority-2, which precede 1.
    Evaluate transport selection, not concurrent claim commits or finish times.
    Acknowledgements must finish before the next selection; this case includes
    no returned prompts. Preserve the explicitly accepted native returned-message
    exception without asserting strict priority or any bound for that path.
11. **Capacity and non-preemption.** With one worker running low-priority A,
    publish low-priority B and high-priority C, confirming both before releasing
    A's action gate. A continues; C is next selected/executed, then B. No private
    waiting buffer may reserve B during A. Assert this with causal controls and
    observable job states/transport operations, not sleep-based timing guesses or
    a supposed global start/completion ordering across multiple workers.
12. **Regression and isolation.** Existing spec 01–02 checks continue passing.
    New demos/checks use disposable DBs/queues/Compose projects, bounded polling,
    owned process cleanup and diagnostic failure output. Documentation must state
    remaining recovery, returned-priority and body-size limitations explicitly.

## Accepted implementation decisions

The user accepted every recommendation below, including its documented costs.

| ID | Recommendation and reason | Alternative / cost if accepted |
| --- | --- | --- |
| D1 | Add a validated list-query model and JobPage; Store.list_jobs owns one parameterized filtered ordered query with limit+1. Parse integer query text explicitly as decimal integers; reject repeated supported keys and unknown keys with 422 so single filters cannot silently select one value. Start with existing indexes; record representative EXPLAIN evidence for unfiltered, status, type and combined queries. | Framework-first query handling is shorter but may ignore extras/repeats. Cursor pagination changes the agreed API. Existing indexes may require sorts/scans; no scale or latency target is implied. Add an index only with concrete evidence and an explicit recorded choice. |
| D2 | Store.cancel uses existing READ COMMITTED transaction and job-first row lock, then clock_timestamp(). Preserve error, started_at, available_at and checkpoint alongside immutable/current-cycle fields; set only status/finished_at and ensure ownership stays cleared. Preserve result=null. Reject nonempty command bodies (including {} or null) with 422; empty bytes are the no-body request. | Clearing error would discard useful prior failure context; changing eligibility or checkpoint would add reset semantics. Summary preservation refines the previous contract through accepted D2. Ignoring a supplied body is simpler but hides caller mistakes. No new history outcome or command receipt is needed. |
| D3 | Keep cancellation DB-only; leave outstanding intents/publication unchanged and use existing worker state classification. Return 503 on uncertain commit with command-specific advice; do not internally replay or add a receipt table. | Skipping cancelled intents may reduce broker traffic but needs extra publisher bookkeeping and cannot eliminate a send already in flight. Reconciliation inside the request increases bounded latency; safe repeated cancel plus GET suffices for this API. Accepted cost: harmless stale prompts and possible 503 after a successful commit. |
| D4 | Carry forward spec 01 D9's interim absence of a general body/string ceiling; retain agreed pagination and batch-count bounds. Record limits as unresolved later-delivery work rather than blocking listing/cancellation on an unrelated upload policy. | Adding ceilings now needs numeric values, enforcement before JSON parsing, a defined error contract and regression cases. Deferral leaves large requests/list payloads unbounded in bytes; page count is not a byte limit. No new limit is approved by this milestone. |
| D5 | Extend the existing disposable harness, Store/Broker seams and test-only worker startup control with an externally releasable mock-action gate. The gate affects only mock action completion; real production worker receive/claim/heartbeat/finalization remain exercised. Use barriers for DB races and actual COMMIT reply loss for cancellation ambiguity. | Timing-only tests are smaller but can pass without establishing the required backlog/race. Internal worker mocks hide receive gating. Gate controls must stay outside production payload/API/environment policy; bound waits and keep heartbeat running. |

Keep SQL and transactional decisions behind Store and AMQP behind Broker; API only
validates, maps errors and serializes responses. Do not add a generic repository,
arbitrary status mutation endpoint or priority strategy framework for two operations.

## Confirmed verification seams and controls

Existing seams are accepted through spec 02; the user explicitly confirmed all
new scenarios and controls below before spec 03 test implementation.

| Seam | Behavior and evidence | Determinism and gaps |
| --- | --- | --- |
| Public HTTP with separate API, worker and maintenance; real PostgreSQL/RabbitMQ | Listing filters/AND, default/boundary/empty/final pages, full Job and validation; pending/scheduled/retry-wait cancellation, repeat/conflict/missing, key replay; broker-independent cancellation; composed non-preemption journey | Own DB or known complete fixtures for global listing; fixed creation timestamps only as fixture setup for ties. Reuse injected webhook outcomes for automatic retry. Test-only action gate holds A until B/C publication is confirmed. No browser, load or total-order claim. |
| Production Store against real PostgreSQL | Page tie ordering; concurrent cancels; claim/cancel and scheduler/cancel with each winner forced; rollback, no additional attempts/intents and cancelled classification; full outbox ordering before a small limit | Use external row-lock/transaction barriers solely for setup, assert via Store.get/inspect/list_jobs/claim/pending_intents. Distinguish blocked in-flight calls from acknowledged commits. Does not establish broker execution or every possible interleaving. |
| Existing PostgreSQL wire-fault boundary plus Store/HTTP | Cancellation commit reply lost with actual commit and rollback; safe 503 guidance; subsequent GET/repeat sees authoritative outcome, no duplicate transition timestamp | Reuse actual proxy and server transaction barriers, no mocked commit exception. After rollback separately demonstrate that a winning claim makes repeat conflict. Finite fault cases, no exhaustive partition claim. |
| Production Broker with real fresh quorum queue | Confirmed mixed fresh backlog selects 3 before 2 before 1 independently of publication order; existing redelivery remains safe | No receivers until all sends confirmed; own queue and sequential receive/ack. Existing return test proves recoverability, not a bound or priority guarantee on returns. No HA/performance claim. |

For listing tests, isolate the database or account for its entire fixture population;
there is no public fixture-prefix filter. Do not add one for tests. Race controls
must establish which transaction holds the lock and release it explicitly; sleeps
alone do not prove the winner. Exercise published stale prompts through the real
worker, not just Store classification. Use one worker for causal A/C/B observations;
ordinary HTTP polling can miss intermediate states and is not by itself a selection
trace. Keep broker-level priority evidence separate from HTTP completion evidence.

Local verification: add `python3 scripts/check-spec03.py`, extending the
existing fresh spec 01+02 harness to run regressions, Ruff and composed spec 03
journeys. This command is now implemented. Reuse Docker/Compose and locked application
runtime; do not add host dependencies or a CI platform. If CI is later requested,
run the same owned-resource check in a Docker-capable runner.

## Implementation sequence

1. Add listing through HTTP/Store with one behavioral red/green slice, then filters,
   pagination/ties and agreed validation cases. Inspect representative query plans.
2. Add transactional cancel and HTTP mapping; demonstrate pending/scheduled cancel,
   repeated success, conflicts and keyed replay, preserving agreed summaries.
3. Add controlled claim/scheduler races, rollback and cancellation wire faults;
   verify stale prompt retirement and broker-independent cancellation.
4. Verify outbox full-candidate ordering and fresh Broker priority independently.
   Add the test-only action gate and one-worker non-preemption process journey.
5. Extend fresh Compose verification/demo, run required regressions once after the
   final changes, reconcile docs/AI usage/evidence and commit the completed slice.

Review each slice before moving on; a failing existing priority implementation is
something to diagnose against the accepted contract, not permission to weaken it.

## Reproducible demonstration to deliver

In a fresh owned project, start API/maintenance without a worker. Submit a future
email and several immediate jobs with mixed priorities. Show GET /jobs with AND
filters and pagination. Cancel one pending and the scheduled email; repeat cancel
and show unchanged finished_at. Let outstanding prompts publish, start the worker
and show cancelled jobs remain cancelled with no attempts while live jobs complete.
Use the separate controlled A/B/C journey and Broker selection check for actual
priority evidence; default completion times alone do not establish ordering.

Also demonstrate 409 on a known processing/completed/failed job and successful
DB-only cancel while the broker is stopped. Restore dependencies, stop owned
processes and clean only resources created by this run. Do not imply automatic
recovery of a stranded PROCESSING job before spec 04.

## Completion evidence and limitations

Implementation is complete under accepted D1–D5, without schema/dependency or
production worker/broker-policy changes. The delivery commit is the commit containing
this completion record, titled `Implement spec 03 listing, cancellation and priority verification`;
resolve it with `git log -1 --format='%H %s' -- docs/specs/03-inspect-and-control-queued-work.md`.

Fresh command: `python3 scripts/check-spec03.py` (exit 0), owned project
`queuekit-spec03-db7db210d40b`, image `queuekit-check:db7db210d40b`. The image uses the
locked runtime, no source mounts and empty project volumes. Results:

- **Automated regressions:** 69 tests passed in 103.29s; all prior 53 spec 01/02
  cases plus 16 spec 03 cases. Ruff check and format check passed. Default Store
  backoff remained 30s/60s; composed retry demos used base 1s and polling 0.1s.
- **Listing/cancel contract:** full default/filter/AND/tied/final/empty pages,
  validation, repeat/no-body/key behavior, all ineligible states (including expired
  processing), unchanged budget/history/checkpoint and unavailable-read errors passed.
- **Serialization/uncertainty:** forced cancel/claim winners, both scheduler/cancel
  winners, concurrent cancels and post-lock DB clock checks passed. Actual COMMIT
  reply loss through HTTP exercised commit and rollback, safe 503 guidance, unchanged
  committed repeat timestamp and rollback followed by claim/repeat conflict. A plain
  pending read while the original COMMIT waits is explicitly not treated as rollback.
- **Priority/capacity:** full-candidate outbox priority/time/ID ordering before LIMIT;
  fresh confirmed Broker backlog selected 3,3,3,2,2,2,1,1,1; single-worker action gates
  observed A/C/B while ready-count observations proved waiting work remained broker
  selectable. Real workers retired both prepublished and late cancelled prompts with
  no attempt. Non-preemption runs in actual API/worker subprocesses inside the locked
  test image; the Compose demonstration supplements it, without ordering finish times.
- **Compose journeys:** clean startup/migration replay, completion and key behavior;
  scheduled email, fail-once/exhausted webhook and guarded cycle; broker-down scheduler
  restart/promotion/retry; filtered pages, pending/scheduled cancellation, repeat/key
  replay, confirmed stale prompt and completed conflict; DB-only cancellation while
  RabbitMQ stopped; DB outage/list/cancel guidance and independent liveness; clean
  role shutdown and intentionally failed migration preventing API startup all passed.
- **Query plans:** `scripts/list_query_plans.py` loaded 2,000 rows in its own database,
  ran ANALYZE then EXPLAIN (ANALYZE, BUFFERS) for limit+1=21/offset=0. Unfiltered used
  sequential scan plus top-N heapsort (0.442ms execution). Status used jobs_status
  bitmap scan/sort (0.229ms); type used jobs_type bitmap scan/sort (0.141ms); combined
  used jobs_type plus status filter/sort (0.100ms). These fixture observations justify
  retaining current indexes for this milestone, not a latency/large-data guarantee.
- **Cleanup:** harness exit 0 removed its containers, network, volumes and image;
  independent Docker label/tag queries returned no remaining resources. The separate
  owned incremental-test project `queuekit-spec03-impl-20261203` was removed and
  independently checked too. Each scenario/plan database and controlled worker was
  owned and cleaned. Development storage was not used.

Red/green evidence was observed for initial listing (405), pagination/filtering
(ignored query) and cancellation (404) before adding their implementations. One
expanded scheduled-race fixture initially still created a pending job and failed its
zero-intent assertion; its setup was corrected to schedule the job before the final
fresh run. No accepted behavior was weakened. No new dependencies, indexes, payload
controls, production gate settings or CI platform were introduced.

Remaining limits: changing offset-page membership and deep-offset cost; unbounded
payload bytes under D4; harmless stale cancelled prompts; the native returned-message
priority exception; finite wire-fault coverage; no exactly-once external effects;
no expired-lease recovery until spec 04. Full diagnostic health, report/batch execution,
PENDING repair, cleanup and fairness/aging retain their previously deferred scope.

No spec 03 recommendation remains awaiting approval. Later milestone implementation
remains unauthorized; the next planned discussion is spec 04 crash recovery/ownership.

# Spec 04 — Recover safely from failures

Status: implementation authorized by the user’s direct request on 2026-12-03,
including D1–D6 and the proposed real-service verification scope. This supersedes
the original draft’s review-only restriction. Completion evidence follows below.

## Outcome and baseline

Kill a worker with an active claim, observe lease-expiration recovery and persisted
backoff, then retrieve a successful retry or terminal exhaustion. Restore interrupted
dependencies and demonstrate safe continuation, with no stale database writes,
duplicate attempt accounting or silent loss of a maintenance loop. Drain active
work on shutdown within the configured bound.

Sources of authority:

- [Spec 03 evidence](03-inspect-and-control-queued-work.md#completion-evidence-and-limitations),
  baseline commit `e81dd5c` (`Implement spec 03 listing, cancellation and priority verification`):
  recorded 69 passing tests, Ruff, query plans and Compose journeys. These are
  prior evidence, not checks rerun while drafting this spec.
- [System design](../system-design.md), [ownership topic](../design-questions/02-worker-crash-recovery.md),
  [retry transitions](../design-questions/03-retry-policy.md) and
  [schema](../design-questions/08-database-schema.md): authoritative lifecycle,
  attempt history, DB time, ownership and timing requirements.
- [API contract](../design-questions/09-api-contract.md),
  [queue responsibility](../design-questions/01-job-source-of-truth.md) and
  [open register](../open-design-questions.md): dispositions and uncertain writes.

At the spec 03 baseline, Store implements job-first locking, post-lock clock_timestamp(), conditional
claim/renew/complete/fail, serialized reconciliation and attempt history. Worker
already uses all-async execution, an independent lease watchdog, monotonic budgets,
idle-only receive and bounded finalization. Baseline maintenance supervises independent
publisher/scheduler loops; this milestone adds expired-lease recovery. Runtime already provides
signal handling and bounded drain. Extend these boundaries rather than replacing
them with a generic workflow engine.

## Scope and boundaries

Include transactional recovery, its maintenance loop, outage/renewal reconciliation,
worker supervision, duplicate/restored delivery safety and complete bounded drain
verification. Preserve all spec 01–03 HTTP, priority, cancellation and retry behavior.
No new public endpoint is needed. No schema/dependency change is assumed.

Report/batch execution and checkpoint-specific races stay spec 05. Full worker
presence, diagnostic health and final submission closure stay spec 06. No frontend,
provider integration, exactly-once effects, job runtime timeout, DLQ, aging,
post-publication PENDING repair, maintenance-progress monitoring, cleanup or new
request-size policy. Recovery preserves existing checkpoints without implementing
batch execution. Do not scale maintenance replicas as part of this milestone.

## Acceptance criteria

1. **Independent recovery.** Maintenance scans expired PROCESSING claims every
   configured 5s by default. Recovery works without an old queue delivery or live
   execution worker. Publisher outage cannot block DB-only scheduler/recovery work.
   Expected dependency failures retry with bounded calls; unexpected task failure
   causes visible role failure rather than a silently surviving partial process.
2. **Atomic recovery.** Lock the job, sample DB wall time after locking and recheck
   PROCESSING, the observed claim token and lease_expires_at <= now. In one
   transaction finalize exactly its unresolved matching job/cycle/attempt history
   as lease_expired, record outcome_recorded_at, clear ownership and apply criterion 3.
   A renewed, replaced, terminal or otherwise ineligible candidate is unchanged.
   Missing/inconsistent matching history is an invariant failure and rolls back.
3. **Budget/backoff.** Recovery never increments or refunds attempts. With budget
   remaining, set SCHEDULED, result=null, finished_at=null and available_at from
   recovery transition time plus existing exponential backoff (default 30s after
   attempt 1, 60s after 2). Exhaustion sets FAILED and finished_at at the same DB
   sample, with no new intent. Preserve started_at, cycle, stored budget, priority,
   original input/key and checkpoint. Record a safe lease-expiry error in job and
   attempt. Scheduler alone later commits PENDING plus fresh outbox intent.
4. **Serialization.** Recovery cannot undo a valid concurrent renewal, completion
   or failure. Force each winner where possible: a renewal committed before expiry
   defeats an old candidate; expired owners cannot renew even before recovery runs;
   recovery first rejects all old-token writes. Repeated/concurrent recovery of
   one claim records one outcome/transition only. A later claim has a new token;
   a stale scan may not recover that later claim merely because it also expires.
5. **Crash journey.** Abrupt death after committed claim (including before handler
   execution or after acknowledgement) leaves one charged attempt. After expiry,
   recovery schedules or exhausts it; subsequent attempts use the normal scheduler,
   outbox and claim path. Demonstrate eventual successful retry and exhaustion after
   repeated controlled deaths. A recovery timestamp does not prove when execution
   stopped or whether an external action occurred.
6. **DB outage and ownership.** After observed DB failure, pause new receives and
   cooperative handler progression; leave unresolved deliveries recoverable. Resume
   only after conditional confirmation of current unexpired ownership. Probe success
   alone is insufficient. Bound each attempt's outage wait from its first observed
   failure, without resetting it on unsuccessful probes, by the earlier of configured
   wait and safe local lease deadline. Stop locally on expiry/budget exhaustion;
   do not fabricate FAILED, revive ownership or terminate idle reconnection.
7. **Conservative local timing.** Derive local monotonic deadlines from operation
   start plus confirmed remaining DB TTL, capped by configured lease and reduced
   by safety margin. Response/commit/lock delay consumes this budget. Wall-clock
   changes do not extend a local lease. Never extend the confirmed deadline on an
   unconfirmed renewal; serialize reconciliation with the original transaction.
   Independent lease supervision must stop progression while DB cancellation or
   cleanup is still pending. DB conditional checks remain authoritative.
8. **Uncertain mutations.** Retain the original token/intent/expected cycle across
   uncertainty. A fresh job-row lock must serialize outcome inspection with an
   original in-flight transaction. For renewal, resume only from confirmed valid
   ownership; for completion/failure, consult matching attempt history before another
   write and never rerun the action. Recovery ambiguity cannot double-finalize,
   restart backoff or mutate a later token. Publication ambiguity may duplicate
   prompts but cannot drop the durable intent before confirmed publication.
   Preserve existing submission/retry/cancel 503 guidance and regression cases.
9. **Broker interruption and duplicates.** Broker loss pauses receiving/publication,
   not a valid already-claimed action or DB-only housekeeping. Restore/reconnect
   without changing attempt budgets. Unacknowledged prompts return through transport
   restoration; confirmed PROCESSING (even expired), SCHEDULED and terminal prompts
   are acknowledged without execution/recovery. Duplicate fresh/returned prompts
   permit only normal atomic claims; acknowledge only the received delivery. No
   strict priority guarantee is added to the accepted native returned-message path.
10. **Bounded graceful drain.** SIGTERM/SIGINT stops initiating receives/claims.
    A receive/claim already in flight is resolved safely; do not discard a committed
    claim silently. Finish an active action and conditional outcome within the drain
    bound while renewals continue. If the bound expires, stop local tasks and close
    transport; leave an unresolved claim to lease recovery, without refund, forced
    terminal outcome or fresh retry intent. Repeated signals cannot start new work.
    Idle workers and maintenance also exit within bounded cleanup; an interrupted
    transaction rolls back or is later reconciled, never assumed rolled back.
11. **Long-lived supervision.** A healthy action held beyond one lease duration
    remains owned through renewals and is not recovered. Unexpected heartbeat/action
    errors are observed, cancel sibling work and become visible process failures;
    expected ownership/dependency losses follow safe reconnect behavior. No detached
    heartbeat may renew after its local action has been abandoned indefinitely.
12. **Regression/isolation.** Reuse the locked runtime and disposable owned resources,
    bounded polling, explicit causal controls and diagnostic failures. Existing
    checks remain green; record commands, fresh evidence and independently confirmed
    cleanup. No throughput, HA or exhaustive partition claim follows from these cases.

## Proposed implementation decisions

D1–D6 are implemented under the user’s implementation request. The alternatives
below retain their original design rationale.

| ID | Recommendation and reason | Alternative / cost |
| --- | --- | --- |
| D1 | Add Store recovery operations with bounded candidate selection ordered by lease_expires_at,id (initial batch 20). Retain observed tokens; lock each candidate in a short separate transaction, sample clock_timestamp() and recheck token/status/expiry. Reuse jobs_expired index. | A locked batch is shorter SQL but holds several rows through one commit. Separate transactions add round trips and may revisit candidates; no fairness/latency guarantee. Scanning confers no mutation authority. |
| D2 | Finalize matching history and job together with safe error `{code: lease_expired, message: Worker lease expired.}`. Reuse existing backoff calculation; preserve terminal available_at as failure does. Share only concrete transition logic if it reduces duplication without merging owner and recovery eligibility. | Separate implementations are easy to read but can drift. A generic transition framework obscures distinct authorization rules. No synthetic handler failure or new receipt table. |
| D3 | Add QUEUEKIT_RECOVERY_INTERVAL=5, positive finite validation; keep existing 30s lease/10s renewal, DB/broker timeouts 5s, retry interval 1s, outage wait 10s, safety margin 1s and worker drain 15s. Maintenance retains its existing 5s drain. Enforce that heartbeat interval plus DB timeout leaves the configured safety margin. | Existing defaults are accepted starting values, not tuning evidence. Stricter startup validation can reject previously accepted unsafe configurations; tests with shorter leases must shorten associated bounds too. Presence timing remains spec 06. |
| D4 | Treat uncertain renewal as paused ownership: retain the old confirmed local deadline, reconcile under the job lock on a fresh connection, and derive TTL from the resulting DB state before resuming. Recovery can safely rescan after uncertainty because every mutation rechecks the captured token and unresolved history; inspect old-token history when explicit outcome confirmation is needed. Reuse existing completion/failure reconciliation. | Blind renewal retries may extend ownership before learning the prior outcome; a connectivity probe cannot authorize resumption. Reconciliation adds reads and can abandon work whose outcome remains unknown within bounds. |
| D5 | Extend existing async supervision and runtime drain rather than introducing handler threads/processes. Resolve already-started claim operations during drain; allow their owned action only inside the remaining drain/lease bounds. Unexpected task faults fail the role visibly; expected outages retry. | Immediate abandonment is simpler but wastes an already charged attempt. Draining may take up to its bound and cannot undo in-flight effects. No registry/health expansion is needed here. |
| D6 | Extend existing process gates and real PostgreSQL wire-fault controls for recovery, renewal, DB/broker interruption, signal drain and stale-owner release. Controls remain test-only, with event/barrier acknowledgements and bounded release. | Sleep-only tests cannot establish which owner or transaction won. No production payload switches, arbitrary state-mutation API, or host dependencies. |

## Proposed verification seams and controls

Prior seams remain accepted through spec 03; the expanded scenarios/controls below
were authorized with the implementation request.

| Seam | Behavior and evidence | Determinism and gaps |
| --- | --- | --- |
| HTTP plus real API/worker/maintenance/PostgreSQL/RabbitMQ processes | Kill claimed workers; observe retry/exhaustion, short/long DB outage, broker restart, healthy long action, graceful and bound-exceeded shutdown | Existing external mock-action gates and deterministic webhook outcomes; kill only owned processes; gate confirms claim/action phase. Poll HTTP for outcomes, use Store inspection separately for private ownership/history evidence. Does not prove every transaction ordering or real external effects. |
| Production Store against real PostgreSQL | Recovery budget/history/timestamps, old-token rejection, stale candidates, renewal/completion/failure races, rollback and concurrent recovery | External row-lock barriers plus controlled fixture deadlines; production uses DB clock. Assert through Store.get/inspect/recovery operations, not private calls. Include exact expiry boundary and post-lock clock sampling; fixtures are not process-crash evidence. |
| Real PostgreSQL wire-fault boundary plus Store/processes | Actual lost COMMIT replies for renewal/recovery with commit and rollback; outcome after later state movement; retain existing claim/complete/fail/submission/retry/cancel cases | Deferred-COMMIT barriers keep original transactions in flight after caller error. Explicitly verify blocked reconciliation and release it; a read before original completion is not rollback proof. Finite faults only. |
| Production Broker plus controlled worker processes | Restored unresolved delivery, duplicate prompts around recovery, interruption after confirmation before outbox marking, no receive while busy/paused/draining | Fresh owned queue, confirmed publications, explicit connection/process fault gates; observe dispositions and attempt histories. Transport return behavior carries the accepted priority exception. Not a broker durability/HA benchmark. |

Use shortened valid timing only for explicitly recorded process tests; keep checks
for production defaults and fixed 30s/60s arithmetic at Store level. Use an injected
monotonic clock only where needed to demonstrate local wall-clock independence;
real DB expiry/lock/fault cases must not substitute a mocked Store or fake commit.
Do not implement speculative batch checkpoint tests before spec 05.

Deliver `python3 scripts/check-spec04.py`, extending the existing fresh Docker/Compose
harness with spec 01–03 regressions, Ruff and the new controlled journeys. It extends the owned-resource harness. No CI platform is requested; a future Docker-capable runner should
invoke this same owned-resource command.

## Implementation sequence

1. Add one Store recovery red/green slice through lease expiry to SCHEDULED, then
   exhaustion, history preservation, repeat/rollback and forced serialization cases.
2. Integrate the independent supervised recovery loop; demonstrate actual worker
   death followed by scheduled retry and successful HTTP retrieval.
3. Close renewal/outage ambiguity gaps and prove conservative deadline/pause/resume
   behavior with real wire faults and short/long dependency interruption.
4. Verify duplicate/restored delivery, broker-independent recovery, long-action
   renewal and supervised role failure. Complete graceful/bounded drain journeys.
5. Run the fresh integrated harness after final changes; reconcile authoritative
   docs, README/DECISIONS/AI_USAGE and evidence, review and commit the milestone.

Review each behavioral slice before continuing. Do not weaken ownership predicates,
attempt accounting or outage pause policy to make a process test pass.

## Reproducible demonstration to deliver

Start an isolated project and gate mock email A after a confirmed claim. Kill that
worker without graceful shutdown. Show A remains PROCESSING until DB lease expiry,
then SCHEDULED with attempts=1 and lease-expiry error, and no immediate publication
intent from recovery. Show backoff eligibility, scheduler promotion, a fresh worker
claiming attempt 2 and eventual COMPLETED. Inspect the two attempt outcomes through
Store. Run the separate repeated-death exhaustion case; show no fourth automatic
claim and that guarded manual retry still grants one fresh cycle.

Separately hold a healthy action across renewals, interrupt DB briefly then restore
it before both local bounds, and show conditional ownership permits continuation.
Keep DB unavailable past a bound and show local abandonment followed by persisted
recovery after restoration. Stop RabbitMQ while DB-only recovery/scheduling proceeds;
restore publication and delivery. Finally send SIGTERM during a held action, release
it within drain for successful finalization, then repeat without release to show
bounded exit and subsequent recovery. Record causal milestones, not guessed sleeps.
Clean only owned processes/databases/queues/volumes/images and independently verify.

## Completion evidence and limitations

Implemented and verified on 2026-12-03. The final
`python3 scripts/check-spec04.py` exited 0 for owned project
`queuekit-spec04-84aff117891f`:

- **87 tests passed in 173.22s**, including all spec 01–03 regressions, production
  Store recovery/backoff/exhaustion/history/concurrency/stale-token checks, actual
  renewal/recovery COMMIT-reply loss with commit/rollback, and controlled real
  worker/maintenance/HTTP/DB/broker failure/drain journeys.
- The action gate explicitly remained blocked during observed DB loss, then crossed
  only after restored conditional ownership confirmation. Long loss abandoned local
  execution without terminating idle reconnect; maintenance later recovered it.
- Repeated controlled deaths exhausted three charged attempts; guarded manual retry
  granted one new cycle. Healthy held actions survived beyond a lease duration.
  Graceful drain completed with renewals; bound-exceeded drain left recovery work.
- A real outbox-row lock held marking while a confirmed prompt was received; killing
  maintenance retained the intent. Restart plus transport restoration produced two
  prompts but only one charged attempt. Unexpected heartbeat/recovery invariant
  faults produced nonzero role exits, without fabricated outcomes.
- Pinned Ruff check/format and existing listing query-plan probe passed. Separate
  host-source pinned Ruff checks also passed after the final Compose-only adjustment.
- Compose journeys covered all earlier milestones plus active action completion
  with RabbitMQ stopped, maintenance startup/restart without RabbitMQ readiness,
  DB-only recovery/scheduling during broker loss and completion after restoration.
  Dependency-free liveness, safe 503 guidance and failed-migration startup gating passed.
- Harness cleanup independently confirmed no owned containers, volumes, network or
  verification image remained. Incremental project `queuekit-spec04-dev` was also
  removed and independently checked. No ordinary development volumes were removed.

Evidence is finite: Store COMMIT ambiguity and worker wire-outage controls exercise
separate scenarios, not an exhaustive combined fault/partition/clock-jump matrix.
The pre-handler gate is before the mock action; no real provider effect is tested.
Recovery timestamps prove durable transition time, not when execution stopped.
Batch execution/checkpoint races remain spec 05; presence/diagnostic health remain
spec 06. No throughput/HA or exactly-once execution claim follows from these checks.

Accepted limits remain: possible external overlap/duplicate effects, committed claims
charged before handler execution, outage/load-dependent recovery latency, a single
maintenance-process availability bottleneck, native returned-message priority
exception, deferred PENDING delivery-loss repair, finite fault coverage and unbounded
general request bytes. Do not advertise recovery as exactly-once execution.

# Poison-message DLQ: agreed implementation specification

## Status and authorization

Policies and verification scope below were explicitly accepted on 2026-12-04.
The user then redirected the current session: **do not implement the DLQ here;
prepare a clear specification for a new session to implement.** This document is
that handoff. No DLQ runtime source, tests, CLI or topology has been implemented.
Do not infer implementation authorization for the current session from the earlier
four-task request. A future implementation session should follow its own user request.
Autoscaling is also explicitly excluded from the current session and is not part
of this specification.

Read AGENTS.md, assignment-plan.md Resume here, system-design.md, the relevant
open-design-questions.md entries and [decision history](../nice-to-have/dlq.md).
Inspect current Broker/Worker/Store and harness before changes. Preserve existing
working-tree changes. JobLog remains best-effort JSON process output only: no log
table, persistence pipeline, retention infrastructure or persisted-log API.

## Goal and accepted scope

Remove unusable prompts from active consumption while retaining their original
bytes for deliberate inspection/discard. This is message quarantine, not a second
job failure lifecycle or a way to execute work.

| Observed case | Required disposition |
| --- | --- |
| Body cannot be decoded/parsed as the existing job-ID prompt format | Immediately quarantine as `invalid_prompt`; no DB claim or execution attempt |
| Production Store's authoritative PostgreSQL classification confirms job absent | Immediately quarantine as `missing_job`; no placeholder or attempt |
| DB timeout/outage or unresolved claim/classification | Preserve original unacknowledged/recoverable; never infer poison from failure |
| Known scheduled/processing/completed/cancelled/failed job | Existing state-based duplicate disposition, without quarantine or a new attempt |
| Ordinary action failure, including `execution_timeout`, or exhausted FAILED job | Existing DB failure/retry/exhaustion/history; no quarantine |
| Eligible pending job | Existing atomic claim, charged attempt, lease/token supervision and execution |

Use the existing parser and fresh locked READ COMMITTED Store classification.
Do not add a message version format, negative cache, replica lookup, delayed
missing-job recheck or new recovery authority. Poison delivery count is unrelated
to job attempts. A retry/manual cycle still needs ordinary DB eligibility.

## Durable handoff protocol

1. Classify poison conclusively. If classification is unresolved, do not proceed.
2. Ensure the separate durable quorum queue `<configured-work-queue>.dlq` exists.
3. Publish a persistent copy of the original bytes with only the diagnostic
   metadata below. Use mandatory routing and positive publisher confirmation.
4. Only after positive confirmation, acknowledge the original received delivery.
5. If publication fails or is uncertain, do not acknowledge the original. Use
   existing bounded broker operations/close/reconnect so it becomes recoverable.
   Do not blindly replay an uncertain acknowledgement tag.

A crash after publication confirmation and before original acknowledgement can
produce duplicate quarantine entries. This is accepted at-least-once handoff,
not exactly-once quarantine. A positive send without routing/confirmation is not
success. Broker disconnect, rejection, timeout or an unknown confirmation must not
silently retire the original. Never store quarantine evidence in PostgreSQL.

The acknowledgement is transport retirement, not execution authority. Do not
change claim/ack-before-action, uncertain-write reconciliation, lease recovery,
action retry accounting, checkpoints or normal terminal-message dispositions.
Diagnostic logging failure must not affect any of these outcomes.

## Topology, limits and retained-queue compatibility

Keep **all existing work-queue declaration arguments unchanged**. Add no native
DLX, TTL, length limit or new delivery limit to that retained queue. No deletion,
purge, recreation, volume reset or development-data migration is needed/authorized.

The new quarantine queue has these fixed initial arguments:

| Property | Required value |
| --- | --- |
| Name | Work queue name plus `.dlq` |
| Durable/type | Durable quorum, nonexclusive, no auto-delete |
| `x-delivery-limit` | `-1`, so repeated inspection/restoration does not discard evidence |
| `x-overflow` | `reject-publish` |
| `x-max-length` | `1000` ready messages |
| `x-max-length-bytes` | `10485760` (10 MiB of message bodies) |
| Message TTL / queue expiry | None |
| Native dead-letter exchange | None |

These are operational ready-queue limits, not exact disk quotas or an exact bound
on in-flight/reserved messages. Quorum queues can slightly overshoot with in-flight
publication; disk overhead and retained broker data are additional costs. Do not
claim strict byte/count enforcement or automatic retention cleanup.

At capacity, reject new quarantine publication rather than evicting old evidence.
The original remains recoverable in the work queue; repeated failures can delay
normal work until an operator frees space. An individually oversized poison prompt
also stays recoverable rather than being truncated or acknowledged as handled.
No invented finite redelivery count may discard it. Keep the source queue's
existing disabled delivery limit.

If a name already exists with incompatible arguments, fail visibly and preserve
its messages; do not delete or silently rename it. Future changes to fixed queue
arguments need an explicit compatibility/migration plan. Validate generated queue
names against broker constraints instead of truncating them. Health's existing
ready-depth field continues to describe the work queue only; no API expansion.

Broker references: [quorum queue limits](https://www.rabbitmq.com/docs/quorum-queues),
[publisher confirms](https://www.rabbitmq.com/docs/confirms), and
[declaration equivalence](https://www.rabbitmq.com/docs/queues).

## Stored data and diagnostic safety

Preserve the complete original body bytes. Add only controlled reason, source
queue name, UTC quarantine timestamp, worker ID and original priority (nullable if
absent). Do not copy arbitrary supplied headers or treat supplied metadata as
trusted. Message/header field spelling is an implementation detail; document the
chosen names and keep CLI output stable once introduced.

Normal logs may record safe reason/context, but never raw body bytes, arbitrary
headers or external exception text that can contain secrets. Use existing safe
structured diagnostics. The CLI can calculate body length and SHA-256 digest
without printing contents. Quarantine records are separate from JobLog output.

## Minimal operator CLI contract

Provide `python -m queuekit.dlq` using the same broker/configuration environment.
Suggested concrete commands for the implementation (routine interface choices):

```sh
python -m queuekit.dlq inspect --limit 10
python -m queuekit.dlq inspect --limit 10 --include-body
python -m queuekit.dlq discard --count 1
```

- Bounded inspection: default 10, maximum 100 entries. Report queue identity,
  existence/ready depth and controlled metadata, body size and digest. Include raw
  bytes only on explicit `--include-body`, encoded safely as base64 in JSON.
- Inspection must not acknowledge messages. Close/requeue reservations on success
  and failure. This may reorder entries; there is no stable snapshot/order promise.
- Discard requires an explicit positive count, maximum 100 per invocation. It
  acknowledges at most that many next available entries and reports actual count.
  It does not target a previously inspected snapshot or delete a job.
- Inspect existing quarantine topology passively. Missing queue is distinguishable
  from an empty existing queue; do not create/repair work queues while inspecting.
  Connection/errors must not be presented as an empty queue. Bound operations and
  close owned connections on every exit.
- No redrive command, automatic replay, API, frontend controls or broad purge.
  If redrive is added later, it must preserve DB eligibility/attempt authority and
  deserves a separate policy discussion.

The CLI defaults/flag spelling above make the handoff concrete; accepted material
behavior is bounded inspection/raw-byte opt-in/explicit discard-next-N without
redrive/API/UI. No general permission question is needed for routine naming.

## Approved seams and test controls

User explicitly accepted these before test implementation:

- Real worker/HTTP/Store/RabbitMQ seams for classification, ordinary-job continuation,
  outage exclusion, ownership/attempt invariants and capacity backpressure.
- Real CLI subprocesses for non-destructive inspection and explicit discard.
- Isolated Compose restart to demonstrate retained quarantine evidence.
- **One new bounded test-only transport subprocess gate:** use the production
  Broker interface to receive, publish quarantine and await confirmation; report
  arrival and pause before acknowledging the original. Kill the process there.
  A later process demonstrates original recovery and possible duplicate quarantine.
  This checks the transport handoff separately from the normal worker journey;
  it does not claim a production worker was killed at precisely that instruction.
- Existing bounded TCP/file action gates, real DB wire proxy/locks and direct
  broker fault setup remain approved. No production payload/env test switches.

Follow the repository's delivery/TDD skill: one failing behavioral test, then the
smallest implementation, then the next slice. Do not mock Store/Broker/internal
collaborators or test private helpers. Additional materially different fault
controls/seams still require confirmation; these approvals are not blanket scope.

## Acceptance and verification sequence

1. **Poison isolation:** inject malformed bytes and a parseable missing job ID into
   an owned real work queue. Run a production worker and submit ordinary jobs over
   HTTP. Assert poison leaves active consumption, exact bytes and controlled reasons
   are inspectable, and ordinary jobs complete once with unchanged attempt budgets.
   Check absence of supplied body/header secrets in normal process logs.
2. **Outage exclusion:** reuse the DB wire gate to interrupt real lookup/classification
   of a valid job. While unresolved it must not appear in quarantine; restore the
   dependency and complete through ordinary ownership. DB errors cannot prove absence.
3. **Other lifecycle cases:** known terminal/scheduled/processing duplicates, ordinary
   failures, `execution_timeout` and exhaustion remain outside quarantine. Reuse
   existing tests where they already prove eligibility/attempt safety, adding only
   independently useful quarantine assertions.
4. **Handoff failure/capacity:** actual mandatory-route failure/disconnection or
   rejected quarantine publication leaves the original recoverable; no new attempt
   or false success. Fill the owned quarantine queue to rejection using real broker
   limits. Do not assert an exact overshoot count. After explicit discard frees
   space, handoff can progress. Cover an oversized body without silent truncation.
5. **Crash window:** kill the approved transport helper after confirmed publication
   and before original ack. Inspect retained quarantine, observe restored original,
   and demonstrate accepted duplicate quarantine on another handoff. Verify ordinary
   job claim/history authority remains untouched.
6. **CLI:** inspect returns messages on success/failure, metadata omits body by
   default, explicit base64 output reproduces exact bytes, discard acknowledges only
   its bounded current selection, and missing/unavailable/empty are distinguishable.
7. **Retained topology/Compose:** create the original work queue with today's exact
   arguments before introducing the feature; retained valid/poison prompts must still
   work without deletion or precondition failure. Demonstrate poison quarantine,
   restart broker with retained isolated volume, inspect evidence, discard explicitly
   and show ordinary-job completion. No development volumes are a test target.
8. **Delivery gate:** targeted checks, pinned lint/format, then complete fresh
   `python3 scripts/check-spec06.py`, extended with the composed DLQ journey. Clean
   only owned processes, databases, queues, containers, images, networks and volumes;
   independently verify cleanup on failure and success.

Existing starting points: `src/queuekit/broker.py`, `worker.py`, `persistence.py`;
`tests/test_transport.py`, `test_recovery_process.py`, `faults.py`, `gated_worker.py`;
`scripts/check-gaps.py`, `check-spec01.py`, `check-spec06.py`, `timeouts_demo.py`.
Choose a small transport interface that makes confirmation-before-ack explicit and
lets inspection avoid declaring/repairing topology. No unrelated refactor required.

## Completion records and limits

Future implementation must synchronize this task, nice-to-have/dlq.md,
system-design.md, DECISIONS.md, README, AI_USAGE.md, coverage audit, tests/README.md,
open questions, ignored interview-prep note and Resume here. Replace planned
commands/results with executed evidence. Preserve prior timeout/two-worker evidence
as history; it does **not** verify this feature.

Report duplicate quarantine, capacity backpressure, inspection reordering, single
local broker durability limits and finite fault coverage. No HA, strict disk quota,
exactly-once effects/quarantine, automatic redrive or persisted JobLog claim.
Current-session result: **specification only; no DLQ implementation or tests run.**

## Suggested next-session prompt

> Implement the agreed poison-message DLQ in docs/gap-tasks/dlq.md on the current
> gap-fixing branch. Read AGENTS.md and Resume here first; preserve existing work.
> Reuse accepted policies and approved seams/transport gate rather than reopening
> them. Follow delivery/TDD, inspect existing code, surface actual contradictions,
> run targeted and full isolated regression/Compose checks, clean owned resources
> and update authoritative records with actual evidence. Do not implement autoscaling
> or persisted Job Logs.

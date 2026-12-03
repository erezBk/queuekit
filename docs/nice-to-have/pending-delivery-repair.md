# Repair of PENDING jobs after post-publication prompt loss

Status: explicitly deferred by the user to prioritize specs and implementation.
This supersedes the earlier agreement to include periodic PENDING reconciliation
in the initial system. It is optional backlog work, not an unresolved prerequisite
for the current delivery. Do not implement it unless brought back into scope.

## Edge case and accepted limitation

A job remains PENDING in PostgreSQL, its outbox intent is marked published after
confirmed queue acceptance, but its job-ID prompt is subsequently lost from the
queue. The outbox has no outstanding obligation to retry. With this repair feature
deferred, the job can remain PENDING indefinitely. Queue durability/configuration
reduces exposure; it does not establish a universal zero-loss guarantee. There is
no baseline automatic repair for this particular case and no new manual repair
endpoint. Do not claim eventual execution after arbitrary post-acceptance loss.

The retained baseline still retries unpublished/uncertain publication intent,
redelivers unresolved queue deliveries under the selected protocol, promotes due
SCHEDULED jobs with fresh outbox intent, and recovers expired PROCESSING leases.
These paths must not be removed or conflated with this optional PENDING scan.
Claims, attempt accounting, cancellation and manual retry remain unchanged.
RabbitMQ delivery/configuration is delegated separately to the implementation/spec
session under the existing confirmed-acceptance, durability and retention contracts.
The earlier hypothetical ephemeral-queue fallback depended on this repair and must
not be used to justify weakening the selected durable RabbitMQ topology.

## Scope when reconsidered

- Periodically scan long-waiting PENDING jobs from maintenance and create fresh
  outbox intent without changing status or consuming execution attempts.
- Fixed configurable stale-age threshold, scan interval and per-job republication
  cooldown were the earlier direction; no numeric values were selected.
- Measure current uninterrupted PENDING age, not original creation age or earliest
  eligibility. Candidate pending_since and last_reconciliation_requested_at fields
  were never approved. No columns, indexes or new loop are needed for this feature
  in the current delivery.
- Define atomic eligibility checks, intent insertion and durable cooldown recording;
  account for claim/cancel/new-readiness races, publisher bookkeeping, restarts and
  concurrent scans. Do not hold database transactions open over broker calls.
- Decide outstanding-intent suppression across readiness episodes. An uncertain
  publish can leave an old unpublished intent after its prompt has been consumed
  and the job has returned to PENDING. Do not let suppression silently strand work.
- Long waiting also occurs under healthy backlog; duplication is expected. Keep
  existing priority/no-boost rules; decide bounded batching and scan fairness.
- Adaptive timing from observed waits remains a possible future enhancement,
  requiring startup fallback, bounds, smoothing and priority-aware measurements.

## Verification to plan only if restored to scope

Exercise post-acceptance loss, ordinary backlog without loss, repeated scans,
restart persistence, intent/cooldown rollback, claim/cancel races, old outstanding
intents crossing episodes and uncertain publication bookkeeping. Check that repair
cannot change attempts/status or bypass normal claim ownership/priority rules.
No additional tests are required for this deferred feature in the current delivery.

## Archived consolidated design text (superseded for current scope)

The following text is preserved from system-design.md for future design work;
it is not a current implementation requirement.

The outbox preserves outstanding intent and tolerates duplicate publication. Eventual
publication assumes retrying processes and eventual service availability. It does
not itself repair messages lost after queue acceptance and outbox completion.
Add a periodic PENDING reconciliation safety net: identify long-waiting PENDING jobs
and arrange replacement job-ID publication through fresh outbox intent, leaving
status and attempts unchanged. Configure a fixed stale-age threshold, scan interval,
and republication cooldown; defer adaptive timing based on observed queue waits.
Age concerns the current PENDING episode, not original creation. Long waits do not
prove loss; duplicates are expected and cooldown limits repeated publication.
Exact durable coordination, age/cooldown fields, outstanding-intent suppression,
concurrency and timing values remain to be designed. Placement in maintenance is
agreed. This complements queue durability configuration, not a guarantee under
arbitrary service/data loss.

## Archived discussion and unaccepted coordination proposal

Earlier high-level agreements and proposals below are historical. The deferral
above governs current scope; the detailed atomic protocol was never accepted.

## Discussion: where does a lost published message come from again?

Q3: reconciliation safety net and fixed configurable timing agreed; detailed
publication coordination remains open. The queue copy may genuinely be gone,
for example after loss of non-durable queue state or an accidental purge. Exact
loss scenarios depend on queue choice/configuration; ordinary consumption without
acknowledgement is not assumed to destroy a message in the intended protocol.

The durable job still exists as PENDING with its payload in the DB. Because queue
messages are just job-ID prompts, recovery can create a new publication intent and
send a replacement prompt rather than retrieve the original queue message. A
published outbox flag records historical acceptance, not current queue presence.

Chosen approach: periodic reconciliation of long-waiting PENDING jobs, conditionally
rechecking state and recording fresh outbox intent. A slow/backlogged job is not
proof of lost delivery, so this must tolerate duplicates, throttle republication,
and coordinate concurrent scans. It is distinct from expired-PROCESSING recovery
and due-SCHEDULED promotion. Exact responsibility placement and timing are undecided.
Alternative: rely on a queue durability/retention configuration and document the
remaining loss assumption, deferring reconciliation. We chose the safety net;
no application implementation is authorized yet.

### Direction: adaptive timing for PENDING reconciliation

The user favors exploring a safety net and suggests twice average queue wait as an
automatic timing input, explicitly as a direction rather than a finalized policy.
Distinguish stale-age threshold (which PENDING jobs qualify) from scan interval
(how often to check). Example only: threshold 60s, scan every 10s, adds up to roughly
one scan interval before detection absent processing delays. No numbers agreed.

Averages can hide a long tail and mix high/low priority waits. Observed claim waits
exclude messages that never reach a claim; a complete loss or worker outage may
produce no new samples. Repeated publication under backlog does not add capacity
and can amplify load. Any adaptive threshold needs startup/no-sample fallback,
bounds and smoothing; high percentiles could be considered but add measurement
policy and are not proof of loss either. Measure the current PENDING episode, not
original job creation time or execution duration. Exact timestamps/metrics remain open.

Agreed: start with independently configurable fixed stale-age threshold and scan
interval, plus a cooldown against repeated republication of the same PENDING job.
Leave the job PENDING and create fresh outbox intent without consuming an attempt.
Defer adaptive tuning; no numeric values or field names have been selected.

Required coordination to design next (not finalized):
Recheck PENDING atomically, create replacement outbox intent without changing job
state/attempt count, avoid another outstanding intent for the same readiness episode,
and throttle repeated republication using a durable cooldown. Exact coordination,
cooldown timestamp, publication confirmation, batching and priority interaction
need design; these details are not yet an agreed reconciliation protocol. Adaptive tuning is
a possible later improvement, not automatically a new assignment Nice to Have item.

## Proposal: coordinate PENDING reconciliation atomically

Status: presented for discussion; not agreed.

Use one short database transaction per candidate job, serialized with claims and
other reconciliation scans through the job row. Recheck that it is still PENDING,
that its current PENDING episode is old enough, that its durable reconciliation
cooldown has elapsed, and that no outstanding publication intent already exists
for this job. If eligible, insert fresh outbox intent and record the reconciliation
request time atomically. Leave status and attempt count unchanged. Do not hold the
transaction open while talking to the queue.

Measure age from entry into the current PENDING episode, resetting it on every
transition into PENDING; republication does not reset that age. Measure the proposed
cooldown from the committed replacement-intent request, not from scan time or a
successful broker call. A rollback records neither intent nor cooldown. Outstanding
intent suppresses replacement even after cooldown expires: the publisher retries it.
After it is marked published, both age and cooldown conditions still apply.

Claims and scans must serialize their final checks: claim first means no new intent;
reconciliation first may leave a redundant prompt after a later claim, which is safe
under existing DB claim rules. Concurrent scans must not both pass the checks.
The publisher's outstanding-to-published transition and all intent-producing paths
must be included when designing the concrete locking/uniqueness protocol; an
ordinary independent read followed by insert is insufficient. Cross-episode handling
of an older outstanding intent remains to be specified before finalizing schema.

Alternative: an in-memory timer/scan leader is simpler locally but loses cooldown
on restart and does not protect against other processes. A durable transaction
keeps correctness local to persisted state, at the cost of job-row contention and
coordination rules. Exact SQL, field names, clock semantics, and numeric settings
remain open. This proposal does not establish that a stale job's message was lost.

## Review follow-up: what is missing from durable PENDING reconciliation?

Status: problem explained; no new coordination/schema agreement. The earlier atomic
coordination proposal remains unaccepted. User delegated RabbitMQ delivery/config
mechanics to a future implementation/spec session and prioritized this topic now.

Agreed purpose: replace possibly lost prompts for long-waiting PENDING jobs through
fresh outbox intent, without changing job status or charging attempts. Historical
publication acceptance is not current queue presence; long waits also occur under
healthy backlog, so replacement may be redundant.

The missing contract spans four related questions:

1. How to persist entry into the current uninterrupted PENDING episode. Creation
   age includes earlier scheduling/execution/retry cycles; available_at is earliest
   eligibility and may precede actual scheduler promotion. Neither supplies that
   agreed episode age. A dedicated pending_since is a candidate, not accepted.
2. How to remember replacement requests across maintenance restarts and bound
   repeated republication. Scan interval is global frequency; stale age is eligibility;
   cooldown throttles one job. Recording cooldown separately from intent creation
   can suppress needed repair after a crash or cause repeat requests after restart.
3. How to handle already outstanding intent, including older readiness episodes.
   An uncertain publish may leave an unpublished intent after its prompt was delivered
   and used for an attempt; it can survive until the job becomes PENDING again.
   Decide which outstanding intents suppress new ones and how progress is retained.
4. How final checks/intent creation serialize with claim, cancel, scheduler/manual
   retry, other scans and publisher bookkeeping. Scan results alone are not authority.
   A claim/cancel winning first should prevent a replacement for stale scanned state;
   reconciliation winning first can leave a harmless duplicate after a later claim.

Durable means process restart preserves the information needed to make the same
eligibility/throttling decisions. It does not mean precisely one broker prompt or
proof of loss. One maintenance instance reduces competing scans but does not remove
worker/API races, restart persistence or publisher-loop coordination.

Next proposed question: measure waiting time using an explicitly persisted start
of each PENDING episode, set on entry, without resetting it on republication. This
is a discussion direction only; no timestamp column, reset/clearing rule, cooldown
origin or cross-episode intent policy is accepted by this explanation.

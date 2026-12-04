# Open Design Questions

## Current gap implementation — 2026-12-04

User initially authorized all four tasks sequentially, then explicitly deferred
autoscaling and then DLQ implementation for this session; DLQ scope is its agreed
future-session specification only. Two-worker proof and its full
gate passed. Timeout policy is now explicitly accepted: configurable 60s per-attempt
monotonic budget over actions/checkpoints/outage pauses, excluding finalization;
normal `execution_timeout` failure/retry/exhaustion with lease authority retained.
Implemented and complete gate passed (140 tests in 403.71s plus Compose/cleanup); see [timeout agreement](nice-to-have/job-timeouts.md#agreement--2026-12-04).
DLQ classification is accepted: immediately quarantine malformed prompts and
PostgreSQL-confirmed missing jobs only, excluding ordinary failures/exhaustion and
dependency outages. Handoff accepted: persistent mandatory confirmed
republish to separate durable quorum `<work-queue>.dlq`, then original ack; allow
duplicate quarantine after crash, preserve retained work-queue arguments. Storage
accepted: allowlisted diagnostics plus original bytes, 1,000 ready messages/
10 MiB bodies with reject-publish, no TTL/eviction (slight quorum overshoot possible).
Operator CLI scope accepted: bounded metadata inspection/raw bytes opt-in and
explicit discard-next-N, no redrive/API/UI; inspection can reorder and discard is
not snapshot-based. User accepted the new bounded post-confirm/pre-ack transport
subprocess gate and verification scope. User then explicitly deferred DLQ
implementation to a new session; use [the agreed specification](gap-tasks/dlq.md),
without starting runtime/tests/topology here.
Autoscaler owner/policy/verification choices remain unresolved and explicitly
deferred for this session. The presented host-side controller was not accepted.

## Gap implementation handoffs — 2026-12-04

User requested task writeups for separate sessions, with no implementation this
turn. See [handoff index](gap-tasks/README.md). The two-worker gate proof reuses
existing capability. Timeout/DLQ policies remain unresolved. Autoscaling is an
optional unaccepted proposal with process ownership, metric, hysteresis and safe
scale-in choices; see [scaling discussion](design-questions/12-worker-scaling.md).


## Assignment coverage audit — 2026-12-04

Current logging scope: structured Job Log model for existing JSON process output.
User explicitly excludes planning/implementing persistence. The PostgreSQL proposal
is superseded, not deferred. Fields are accepted and integrated with the existing formatter; see
[Job Log topic](design-questions/11-job-logs.md#job-log-model--structured-output-only).
Diagnostic failure isolation remains agreed.

[Checklist audit](assignment-coverage.md): job runtime timeout enforcement is absent
and has no selected policy/spec; its previously missing dedicated planning record
is now [job timeouts](nice-to-have/job-timeouts.md). The existing [DLQ backlog](nice-to-have/dlq.md)
remains deferred and unimplemented. Multiworker capability has atomic-claim evidence
but no dedicated simultaneous two-live-worker execution demonstration was found.
Bounded shutdown and native returned-message priority are existing qualifications,
not new decisions. Autoscaling is outside the assignment lists and has no policy.
The audit authorizes no application changes or new test seams.

## Client workload burst follow-ups

Resolved for the directly authorized dashboard implementation: cap 100,
one priority per mix, UUID request identity, atomic receipt/jobs/outbox commit,
same-input replay and changed-input conflict. No generator lifecycle or partial
acceptance. Dedicated run-filter/history UI remains an optional future enhancement;
the response already returns the generated job IDs. See the
[client implementation record](design-questions/10-client-app.md#implementation-authorization--2026-12-04).

## Current resolution override — specs 01–02

On 2026-12-03 the user accepted all spec 01 recommendations and its proposed
behavioral seams, authorizing incremental implementation. See the [concrete protocol
record](specs/01-submit-and-complete.md#implementation-authorization-and-concrete-protocols-2026-12-03)
and [system design](system-design.md#spec-01-implementation-and-accepted-protocols).
This supersedes older statements below that spec 01 SQL/transport protocols,
timeout/drain defaults, cross-field constraints, UUID variant or seams remain open.
Q1 and Q4 concrete mechanics are resolved through spec 02. The user explicitly
approved spec 02 D1–D6 and verification controls on 2026-12-03; Q2 scheduler/failure/
manual-retry mechanics are implemented as described in the resolution below.
Expanded recovery/outage verification remains spec 04. Q3 stays deferred.
D9 accepts an interim absence of a general body ceiling, without inventing limits.
No job/worker/history cleanup is implemented. Full diagnostic health/presence and
future external-effect idempotency policies remain open for their milestones.

## API contract agreed; implementation follow-ups open

User accepted all six assignment APIs and input/output schemas together. See
[agreed contract](design-questions/09-api-contract.md). Routes, models, pagination,
cancellation, retry, errors, health and extended S12 comparison/normalization and
lifetime key bindings and original-schedule column are resolved. Atomic concurrency, concrete
request-size limits, DB clock/query details and health probe mechanics remain open.
The assignment-plan resume pointer controls discussion order.

A central register of important unresolved questions discovered during design.
Detailed explanations and follow-ups stay in their topic documents; this register
helps us revisit them without losing track. An entry is not an agreed design.

Review this register when finishing a topic, choosing technologies, and before
implementation/review. Resolve an entry only after agreement; retain its ID and
link to the recorded decision instead of deleting it. Distinguish required design
questions from optional improvements.

## Q1. What happens to a queue message when its job cannot be claimed?

Status: resolved for spec 01, including concrete mechanics in the current resolution above.
Acknowledge after confirmed successful claim commit,
before handler execution, relying on database lease recovery and scheduler/outbox
for retries when budget remains. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-when-to-acknowledge-a-successfully-claimed-message).
Also agreed: acknowledge a message confirmed from committed authoritative DB state
as PROCESSING regardless of lease expiry, without execution or attempt
consumption. A rejected claim alone does not establish that state. See the
[decision](design-questions/01-job-source-of-truth.md#follow-up-a-message-for-processing-with-an-expired-lease).
Only recovery handles lease expiry; consumers do not opportunistically recover.
Acknowledgement failure after confirmed claim: retry once where safely supported,
with bounded calls; otherwise log and proceed under valid ownership/lease. Success
is not required for execution. See [decision](design-questions/01-job-source-of-truth.md#follow-up-acknowledgement-fails-after-a-confirmed-claim).
Concrete job-row locking, idle pull/ack/close and bounded retry mechanics are implemented in spec 01.

Discovered while discussing delayed retries and worker crash recovery:

- A received message may be removed, reserved, or redelivered depending on the
  queue and acknowledgement protocol. Receiving it does not establish its fate.
- Recovery can arrange a new publication while an old message still exists.
  Multiple messages may therefore reference the same database job.
- Atomic claims protect eligibility but do not specify how to dispose of messages
  when claiming fails.

Current disposition agreements and remaining mechanics for each case:

- Job is SCHEDULED: acknowledgement agreed, including overdue SCHEDULED jobs;
  scheduler/outbox supplies fresh delivery. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-a-message-for-a-scheduled-job).
- PENDING with future available_at: resolved by making PENDING establish time
  eligibility. Workers do not recheck the timestamp; use the normal claim path.
  Earlier repair proposal superseded. See the [agreement](design-questions/01-job-source-of-truth.md#follow-up-pending-establishes-time-eligibility).
- Job is PROCESSING, including expired leases: acknowledgement agreed above; lease-expiry transitions belong exclusively to recovery. Exact classification mechanics remain open.
- Job is COMPLETED, CANCELLED, or terminally FAILED: acknowledge the specific
  received delivery once reliably confirmed from committed authoritative DB state,
  without execution/attempt consumption. Concurrent manual retry creates fresh
  outbox intent; never purge by job ID. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-messages-for-terminal-job-states).
- Missing job: agreed diagnostic logging plus acknowledgement of only the received
  delivery after a successful authoritative lookup reliably confirms absence. No
  execution, placeholder, or attempt consumption. DB errors/stale negatives are
  insufficient. See the [decision](design-questions/01-job-source-of-truth.md#follow-up-a-message-references-a-missing-job).
- Old messages: job-ID prompts may claim current PENDING work, including a later
  retry cycle, through the normal atomic claim. No cycle/delivery generation is
  needed for lifecycle safety. See [reasoning](design-questions/01-job-source-of-truth.md#follow-up-old-messages-and-retry-generations).
- DB unavailable during claim/classification: baseline agreed; pause new receives,
  preserve unresolved deliveries unacknowledged/recoverable, and retry DB access at
  a configurable fixed interval with bounded timeouts. API returns friendly 503
  when persistence cannot be confirmed; uncertain submission retries reuse the
  idempotency key. See [decision](design-questions/01-job-source-of-truth.md#follow-up-database-unavailable-during-claim-or-classification).
- Uncertain claim commit: safety requirement agreed under Q4; concrete protocol open.

For each action, identify what guarantees future delivery if work remains, and
avoid both losing eligible work and repeatedly redelivering unusable messages.
Cycle/delivery generation is unnecessary for the current job-ID prompt contract;
protocol-format versioning and priority ordering remain separate concerns.

Related: [queue responsibility](design-questions/01-job-source-of-truth.md),
[worker recovery](design-questions/02-worker-crash-recovery.md),
[retry policy](design-questions/03-retry-policy.md).

## Q2. Should delayed retries and initially scheduled jobs share one scheduling path?

Status: shared path and concrete scheduler mechanics resolved by spec 02 D1–D6.

Recovery sets SCHEDULED with a future available_at when attempts remain; initially
scheduled jobs use the same waiting state. A scheduler atomically changes due jobs
to PENDING and inserts outbox records. Handler failures can share this path too.
Recovery delay is measured from its persisted recovery transition. Exhausted jobs
become FAILED without automatic republication.

A timestamp is an earliest start, not a guarantee. Recovery and scheduling are
responsibilities placed in the single maintenance process. Spec 02 implements 1s
configurable polling, locked 20-row due batches, SKIP LOCKED and post-lock DB wall
time, with atomic pending/intent writes. Recovery-specific protocols remain spec 04.
Retry defaults of 30s/60s without jitter are implemented; jitter is deferred. Queue
acknowledgement remains Q1 and is not resolved by choosing this scheduling path.

Related: [retry transitions](design-questions/03-retry-policy.md#follow-up-what-should-failure-and-recovery-transitions-look-like).

## Q3. What recovers delivery lost after the outbox record is marked published?

Status: explicitly deferred by the user, not a current spec/implementation blocker.
If a prompt is lost after confirmed publication and the job remains PENDING, the
initial system may leave it PENDING indefinitely. Detailed context, previous
agreements and unaccepted coordination proposals moved to the
[dedicated backlog](nice-to-have/pending-delivery-repair.md).
Unpublished-intent retries, unresolved-delivery redelivery, scheduling and expired-
PROCESSING recovery remain in scope. RabbitMQ delivery/configuration details are
delegated separately to the future implementation/spec session.

## Q4. What should a worker do if it cannot tell whether its claim committed?

Status: resolved for spec 01: fresh READ COMMITTED SELECT FOR UPDATE serializes
verification with original writes, then samples DB wall time and inspects token/lease.

A timeout or connection loss can leave the worker uncertain whether it owns the
job. An error proves neither commit nor rollback. Implementation must verify current
ownership before executing after an uncertain claim: the job must be PROCESSING
with this attempted claim's token and an unexpired lease. If ownership cannot be
confirmed, do not execute. Retain the pre-generated claim token to recognize a
committed own claim without another attempt charge. PENDING permits a fresh normal
atomic claim with a fresh token. Repeating the conditional claim is safe, but
rejection alone is not proof of ownership. Confirmed ownership follows normal
acknowledgement/execution; unresolved DB errors remain unacknowledged. Other confirmed
states use existing disposition rules. Exact DB verification/serialization with an
in-flight transaction, bounded reconciliation, and queue reservation/ack failure
mechanics remain to be designed.
See the [recorded requirement](design-questions/02-worker-crash-recovery.md#follow-up-what-if-the-claim-commit-result-is-uncertain).

Related: [conditional writes](design-questions/02-worker-crash-recovery.md#follow-up-how-do-we-prevent-a-stale-worker-from-saving-results).

## Worker coordination and observability: agreed baseline

Independent pull workers, one active handler per process, all-async supervision,
DB presence registry and statistics sources are agreed. Configurable defaults:
30s lease, 10s renewal/presence, 30s presence staleness, 5s recovery scan. Health
fields and status policy are agreed in the [API contract](design-questions/09-api-contract.md#health).
One maintenance process supervises publisher/scheduler/recovery. PENDING delivery-
loss repair is deferred in its dedicated backlog. Additional maintenance-progress
monitoring is deferred. Local lease tracking/shutdown are implemented in spec 04;
spec 06 implements bounded probes, presence, retained registry rows and delivery checks. See [worker topic](design-questions/02-worker-crash-recovery.md).

## Topic follow-ups still open

The topic documents remain authoritative for their full lists. In particular:

- [Retry policy](design-questions/03-retry-policy.md): database clock semantics, history retention/API presentation and remaining constraints (attempt layout agreed), with current-job/manual-retry HTTP responses and error shape now agreed in the API contract; historical attempt exposure remains separate. Job finished_at and attempt outcome_recorded_at semantics are agreed. Automatic-retry error-summary behavior is agreed. Manual-retry summary resets and current-cycle started_at semantics are agreed. Expected-cycle checks and 409 Conflict on stale/ineligible requests are agreed. Manual-retry cycles preserve stored max_attempts (initially 3). Separate job_attempts storage and preservation are agreed.
- [Batch processing](design-questions/04-batch-processing.md): 1–10 opaque JSON-value items, summary result and checkpoint-derived progress response now agreed in the API contract. Concrete size limits, checkpoint history snapshots and future real action-key scope remain open. Sequential checkpoint resumption stands.
- [Worker recovery](design-questions/02-worker-crash-recovery.md): outage pause and
  bounded wait agreed (configured wait versus established lease validity, earlier
  wins; conditional ownership confirmation before resume). Environment configuration
  initially; concrete names/values, DB timeouts, lease tracking and shutdown are
  implemented in specs 01/04/06. Real provider action-key details remain deferred.
- [Assignment plan](assignment-plan.md#open-questions-for-the-next-discussion):
  versions/tooling, concrete transport and submission-idempotency concurrency
  protocols, remaining scope clarification and behavioral test seams. Technology
  choices, priority policy and cancellation behavior are agreed.

## Assignment Nice to Have backlog

Implement only after mandatory requirements are complete, if time allows. Dedicated
feature records live in `nice-to-have/`; document relevant cases as encountered.

- [Dead-letter queue for poison messages](nice-to-have/dlq.md): candidate cases,
  redelivery/quarantine policy, reliable handoff, inspection/redrive, and verification.
  Deferred feature; baseline confirmed-missing-job logging/acknowledgement is agreed under Q1.

## Deferred improvements to revisit

Post-publication PENDING delivery-loss repair, including its fixed/adaptive timing
and coordination design, is now in the [dedicated backlog](nice-to-have/pending-delivery-repair.md).
It is not an unresolved current-delivery contract.

Jitter is deferred for later addition. The initial configurable retry delays are
30 seconds then 60 seconds without randomness. Distribution and bounds will be
designed when jitter is added; synchronized retry bursts are an accepted initial cost.

Reducing the claim-to-handler crash window is a known improvement opportunity,
not an unresolved attempt-accounting decision. Counting committed claims is agreed.
See the [accepted gap and possible refinements](design-questions/03-retry-policy.md#known-gap-an-attempt-can-be-consumed-before-handler-execution).

## Priority fairness follow-up

User explicitly deferred aging after discussing starvation. Strict base priority
remains initial scope, accepting possible starvation. Fairness rules/mechanism are
future work, not a blocker to priority selection. See [discussion](design-questions/05-priority.md#discussion-starvation-and-priority-aging).

Deferred feature: [priority aging](nice-to-have/priority-aging.md), explicitly parked
by the user; mandatory requirements take priority.

Candidate enhancement: [configurable scheduling policy UI](nice-to-have/scheduling-policy-ui.md). User expressed interest; implementation scope remains unagreed. Initial retry policy is now agreed: retain original priority without boost. UI ideas are centralized in [UI backlog](ui-ideas.md) for frontend planning.


## Queue selection and priority: agreed baseline; protocol open

RabbitMQ is selected: one local node, one durable shared quorum work queue and
retained volume, no HA. The native returned-message priority exception supersedes
original P4; no normalization/custom selector is required. No frequency/duration
bound is promised. See [selection agreement](design-questions/06-queue-technology.md#agreement-rabbitmq-with-returned-message-priority-exception).

D1–D5/O1 and P1–P5 (P4 revised) are agreed. Priorities are 1–3, default 1;
non-preemptive selection applies to available prompts, independently of outbox
publication. Equal-priority queue ordering uses built-in FIFO where provided,
without exceptional-path restoration guarantees. Outbox sorts priority DESC,
intent creation time ASC, stable intent ID before LIMIT. Receive only at idle
capacity, one unresolved delivery at a time, no waiting buffer. No aging/retry boost.
D3 permits empty unreferenced definitions to disappear/recreate without losing
waiting prompts. Ready-depth counts prompt copies excluding reservations; unknown
or partial totals are null with reason.

Open: verified compatible pins/client, priority mapping, essential configuration,
publish confirmation/routing, gated receiving/restoration, bounded operations,
DB/queue protocol integration and final verification mapping. Researched versions
are not accepted pins. PF1 keeps the six required test areas plus necessary focused
protocol checks; no fixed extra count or numerical performance target. Test seams
remain open. Alternatives/history stay in the [queue topic](design-questions/06-queue-technology.md).

## Database, schema and API: agreed baseline; implementation follow-ups open

PostgreSQL, FastAPI/Pydantic and a direct driver with SQL/no ORM are agreed.
Use latest stable compatible releases, verified/pinned at setup. Persistence hides
transaction/ownership mechanics behind a stable interface shared by callers/tests.
Particular driver, migrations, numeric pins and exact interfaces remain open.
See [stack topic](design-questions/07-database-and-api-stack.md).

S1–S11 table layouts/types/nullability and S13 starting indexes are accepted.
Per-job budgets snapshot the configured default (initially 3), survive configuration
changes and manual retry; attempts reset per manual cycle. Attempt history and
composite uniqueness are agreed. No extra attempt/worker indexes initially.
See [schema agreement](design-questions/08-database-schema.md#s11-agreement-four-table-layout-and-attempt-constraints)
and [indexes](design-questions/08-database-schema.md#s13-agreement-starting-indexes).
Remaining constraints and retention/FK deletion are open. PENDING repair state/
protocol is deferred; no additional schema for it is required now.

The [API contract](design-questions/09-api-contract.md) resolves routes, public models,
errors, pagination, cancellation races, guarded manual retry, original-input comparison/
normalization, validation-before-lookup and lifetime key bindings without reuse.
Email/webhook delegate to EmailStr/HttpUrl and native validation messages in the
agreed 422 envelope. Batch items are 1–10 opaque JSON values. General body/other
string limits remain open. The updated_at conflict is resolved by explicit user
decision: omit it from every Job response and retain the accepted schema without
that column. See [API resolution](design-questions/09-api-contract.md#review-follow-up-updated_at-conflicts-with-the-accepted-schema).

S12 storage is accepted: immutable nullable requested_scheduled_at, reusing immutable
type/payload/priority. NULL for omitted/null; preserve explicit past inputs too.
No snapshot/hash/extra table/index. Proposed separately: UNIQUE-key INSERT ON
CONFLICT DO NOTHING followed by separate READ COMMITTED SELECT/compare. This
concurrency protocol remains unaccepted. See [S12 proposal](design-questions/08-database-schema.md#s12-proposal-preserve-only-the-missing-immutable-input).
Other open implementation contracts: DB clock/isolation/locking, query plans and
bounded health probes. No specs, application implementation or exact test seams
are authorized by these design agreements. The resume pointer controls discussion order.

## Spec 00 setup resolution

Version/client/tooling/priority-mapping setup items in Q6/Q7 above are resolved by
[the spec 00 tooling record](specs/00-tooling.md). Future application protocol,
receive capacity, unresolved-delivery timeout, SQL concurrency and public test
seams remain open. Setup checks do not establish their correctness.

## Spec 02 implementation resolution

User requested [spec 02](specs/02-schedule-fail-and-retry.md) and explicitly approved
D1–D6 plus HTTP/Store/wire-fault verification controls on 2026-12-03. This supersedes
the planning handoff that marked those choices unaccepted. Q2 scheduler mechanics
are resolved for this milestone: configurable 1s polls, 20 due rows ordered by
available_at/id, SKIP LOCKED and post-lock wall-time recheck, atomic pending/intent.
Scheduler and publisher run independently under maintenance supervision.

Q1/Q4 failure ambiguity uses a fresh locked job read before matching attempt history;
only confirmed unresolved valid ownership authorizes another failure write. Finalized
history proves an outcome after later state advancement. Guarded manual retry retains
the original cycle across uncertain requests and returns 503 with possible-commit
guidance, without receipt storage or replaying prior success. Backoff defaults 30s/60s,
current positive finite base, fixed multiplier 2 and stored per-job budget; overflow
fails startup/new-job configuration or rolls back legacy failure mutation safely.

Earlier open implementation statements are historical where superseded by specs
00–02. Expired-lease recovery/full outage matrix, later job types, diagnostic health,
listing/cancellation/priority demonstration, input ceilings and deferred PENDING
repair remain outside this milestone. No later implementation is authorized.

## Spec 03 planning handoff

[Spec 03](specs/03-inspect-and-control-queued-work.md) is drafted at the user's
request. Listing/pagination, cancellation and priority policy remain previously
agreed. Concrete D1–D5 are proposals: query validation/plans, cancel serialization
and summary/body handling, uncertain-cancel guidance/stale prompts, continuing the
interim body-limit gap, and deterministic verification controls. None is marked
resolved by drafting. Review D1 first as recorded in the resume pointer; new test
controls require confirmation before tests are written. No application implementation
is authorized. Specs 00–02 and deferred Q3 remain unchanged.


## Spec 03 implementation resolution — 2026-12-03

The user explicitly confirmed every D1–D5 recommendation and proposed verification
control, superseding the planning handoff above. Listing uses validated single
queries, strict duplicate/unknown handling and existing indexes after representative
EXPLAIN evidence. Cancellation locks the job before wall-time sampling, preserves
summary/history/checkpoint, rejects nonempty bodies and gives command-specific
uncertain-commit advice. No intent deletion or broker dependency is introduced.
Controlled Store/wire/process/Broker checks cover races, ambiguity, stale prompts
and scoped priority; see spec 03 for final results. Body/string ceilings remain
unresolved (D4); offset scale, native returned-message exceptions and deferred
recovery/PENDING repair retain their prior scope. No later implementation authorized.

## Spec 04 draft handoff — 2026-12-03

[Spec 04](specs/04-recover-safely-from-failures.md) records proposed recovery and
expanded outage/drain verification. D1–D6 and new controls await review; no later
implementation is authorized. Begin with D1 selection/serialization, then review
remaining choices individually. Existing timing defaults and spec 01–03 agreements
remain accepted; this draft does not reopen them or promote deferred Q3.

## Spec 04 implementation resolution — 2026-12-03

The user directly requested implementation, authorizing D1–D6 and expanded real-service
controls and superseding the draft handoff above. Bounded token-preserving recovery,
per-candidate locking/post-lock DB time, exact atomic history/backoff/exhaustion,
independent supervised maintenance, conditional renewal reconciliation and bounded
outage/drain behavior are implemented. No new endpoint, schema or dependency.
See spec 04 for fresh verification evidence and explicit finite-coverage limits.
Spec 05 report/batch work and spec 06 presence/health remain future milestones;
Q3, maintenance progress monitoring, replication, PENDING repair and general byte
ceilings remain deferred. Earlier "no later implementation authorized" statements
are historical for specs 00–03 and do not restrict this explicit spec 04 request.


## Spec 05 draft handoff — 2026-12-03

[Spec 05](specs/05-execute-reports-and-resumable-batches.md) proposes report/batch
execution, conditional prefix advancement and serialized checkpoint reconciliation.
D1–D6 and expanded item-boundary/wire-fault verification await review, beginning
with D1 as recorded in the resume pointer. Existing payload/progress, automatic
resume, manual reset and full-checkpoint exhaustion behavior remain agreed.
Historical checkpoint snapshots are proposed for omission, not newly agreed;
real external-action key scope remains deferred. No implementation/new tests are
authorized by generation. Spec 06 and deferred Q3 retain their existing scope.

## Spec 05 implementation resolution — 2026-12-03

The direct implementation request supersedes the draft handoff above; the user
separately approved all proposed test seams and bounded item controls. Report/batch
submission, one-step conditional checkpoints, locked uncertainty reconciliation,
sequential prefix resumption, incomplete-completion rejection and full-prefix
exhaustion/manual reset are implemented. Existing schema and progress model suffice;
no historical item/checkpoint snapshots or public attempt endpoint are added. This
resolves their current-milestone scope, accepting the diagnostic limitation. Future
provider idempotency keys and spec 06 health/presence remain open. General byte
ceilings, Q3 and the other deferred operational features remain deferred.

## Spec 06 draft handoff — 2026-12-03

[Spec 06](specs/06-operate-and-submit-the-system.md) drafts agreed health/presence
and delivery closure. D1–D6 and expanded diagnostic/log/lifecycle seams remain
proposals, beginning with D1 per the resume pointer. Bounded cancellation/cleanup,
read-only passive broker inspection, exact reason codes and retained worker history
need review. Older health prose mentions a worker total absent from the exact API
model; D3 proposes following the exact model without adding a field. No runtime
implementation or new tests are authorized. Deferred features remain deferred.

## Spec 06 implementation resolution — 2026-12-03

The direct implementation request and explicit approval of D1–D6/expanded seams
supersede the draft-only handoff. Presence supervision, strict freshness, retained
worker history, passive diagnostics, status/count/reason semantics, structured role
logs and the delivery harness are implemented. Follow the exact API's three fresh
mode counts; no worker-total field is added. Use one shared transient probe process
per API process to isolate cancellation cleanup, at a five-second collection bound.
The slot remains occupied until kill/reap; no driver cleanup tasks accumulate.
README/API topic record exact limits and reason vocabulary. The fresh complete gate passed on source `0de6aa1`; see the spec 06 completion
record for executed results, review scope and finite limitations.
Registry/history growth, maintenance progress, general byte ceilings, Q3 and other
explicitly deferred features remain deferred.

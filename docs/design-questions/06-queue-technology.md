# Queue technology: learning and requirements comparison

Current scope override: user explicitly deferred automatic repair of PENDING jobs
after post-publication prompt loss. Earlier references to that repair below are
historical, not current transport guarantees or required work. Keep the selected
durable RabbitMQ topology; do not rely on the earlier ephemeral fallback. Essential
RabbitMQ delivery/configuration is delegated to the implementation/spec session.
See [backlog](../nice-to-have/pending-delivery-repair.md).


Status: RabbitMQ selected with explicit returned-message priority exception.
Topology, pinned versions/client, essential configuration and final protocol remain
open. Earlier comparisons/recommendations below are historical, not competing
current decisions. Verified against official
project documentation on 2026-12-03; no runtime experiments or application changes.
Current RabbitMQ pages identify themselves as 4.4; strict quorum priority was
introduced in 4.3. Pin an actual broker and client version before implementation.
BullMQ comparison below uses its Redis backend; current documentation also offers
a PostgreSQL backend. Neither backend nor a package version has been selected.

## Requirements first: user redirection

User requested an explicit technology-independent checklist before evaluating the
article's non-streaming alternatives. The canonical checklist is now in
[system design](../system-design.md#queue-technology-selection-requirements).
It consolidates prior agreements as QT1–QT10 and distinguishes open durability,
metric and ordering details. Native priority and one physical queue are not required;
assess the combined solution. Streaming options are set aside for this comparison.
The matrix below predates this checklist: its native-feature marks are evidence,
not final pass/fail verdicts on complete alternative designs. No shortlist or
technology recommendation has been accepted. Next discuss alternative approaches
against these requirements, one at a time.

## What we are choosing

A producer publishes a message; a broker stores/routes it; a consumer receives it.
An acknowledgement tells the transport that this delivery can be retired. A
publisher confirmation separately tells the producer about broker acceptance.
Neither establishes that our database job completed.

Our queue carries job-ID prompts with transport priority metadata. The database
still owns eligibility, claims, attempt budgets, leases, cancellation, results,
retry scheduling, and submission idempotency. Existing outbox and PENDING
reconciliation responsibilities remain. More built-in job features do not
necessarily make a transport a better match to this architecture.

FIFO means arrival order. Priority selection lets a newer urgent prompt overtake
older less urgent prompts still available for selection. Neither promises handler
completion order with concurrent workers. Running work is not interrupted.

Example: A(low) is running; B(low) is queued; C(high) arrives. Our next available
worker should select C before B if both are available. C cannot overtake B if B has
already been reserved by a worker. Unpublished C is outside broker ordering, as
already agreed.

Prefetch means receiving work ahead of capacity. Because we acknowledge after DB
claim and before handler execution, even prefetch=1 can release another delivery
while the worker is busy. Explicit capacity-aware receiving is necessary. Exact
pull versus push subscription/gating remains a design question, not an agreement.
For RabbitMQ, basic.get is a pull operation and prefetch does not govern it.

## The three kinds of technology

- RabbitMQ is a message broker: message delivery, acknowledgement, routing, and
  publication confirmation are central concepts. Classic and quorum queue types
  have materially different priority behavior. [R1, R2]
- Kafka is a retained event log split into partitions. Traditional consumer groups
  track read progress using offsets; reading does not delete records. Current
  share groups also support individual record acknowledgements and acquisition
  locks. Those improve work sharing, but do not supply urgency ordering. [K1, K2]
- BullMQ is a job library over a storage backend, with workers, transport job
  states, locks, scheduling, and retries. Python and asyncio are supported. Its
  transport job must remain distinct from our authoritative DB job. [B1, B3]

## Requirements matrix

Legend: ✅ direct capability; ⚠️ configuration/adaptation or unresolved caveat;
❌ no native match. A check is a documented capability, not a tested deployment.

| Requirement from our design | RabbitMQ | Kafka | BullMQ, Redis backend |
| --- | --- | --- | --- |
| Carry a job ID and priority metadata | ✅ Message body and priority property [R1] | ✅ Record value/metadata; a priority field alone does not reorder delivery [K1] | ✅ Job data and priority option [B1, B2] |
| Higher-priority available prompts selected first | ⚠️ Quorum 4.3+ provides strict priority for ordinary queued messages; returned-message exception. Classic cycling is not an unconditional strict match [R1] | ❌ No native urgency-based selection across queued records; needs a custom scheduling design [K1, K2] | ✅ Explicit positive priorities select by urgency; reverse our numeric direction and avoid default zero [B2] |
| Higher application number means more urgent | ✅ Same direction; queue type limits range [R1] | ⚠️ Custom policy required | ⚠️ Lower transport number means more urgent; explicit mapping [B2] |
| Parallel workers sharing work | ✅ Competing consumers [R1, R2] | ✅ Consumer groups; partition assignment constrains traditional groups. Share groups permit finer sharing [K2] | ✅ Multiple workers and job locks [B3] |
| Retire only this delivery after confirmed DB claim, before handler | ✅ Manual delivery acknowledgement [R2] | ⚠️ Traditional offset commits advance partition progress, not an arbitrary individual record. Share groups offer individual ack; Python client/version support requires separate verification [K2] | ⚠️ Manually complete the transport job after DB claim; separate transport completion from DB execution outcome [B3, B7] |
| Preserve unresolved delivery on DB outage | ✅ Leave unacknowledged; disconnection can requeue. Timeouts and return ordering need design [R2] | ⚠️ Avoid advancing past unresolved records; share locks expire. Retention/lock/client details need design [K1, K2] | ⚠️ Retain/renew transport lock or allow stalled recovery; do not accidentally terminally fail the only prompt [B3] |
| One active handler per process, no waiting local backlog | ⚠️ Explicit receive gating, not just prefetch=1 [R2, R3] | ⚠️ Control polling/buffering and group liveness [K2] | ⚠️ Concurrency/manual-fetch discipline; do not automatically fetch after early transport completion [B3] |
| Restart persistence and reliable publication handoff | ⚠️ Durable topology, persistent publication, confirms, routing validation, persistent volumes; replication requires multiple nodes [R2, R6] | ⚠️ Producer acknowledgement, replication/ISR, retention and persistent storage configuration [K1, K2] | ⚠️ Redis persistence/AOF, noeviction and volumes; successful add is not automatically an fsync guarantee [B4] |
| Queue statistics for health | ✅ Ready and unacknowledged counts [R4] | ⚠️ Traditional consumer lag is a progress measure, not our logical job count; choose metrics for the selected group model [K2] | ✅ Transport state counts; include prioritized work, using selected version/backend semantics [B5] |
| Duplicate publication and later fresh prompts for same DB job | ✅ Copies can coexist; DB claim governs execution | ✅ Repeated records possible; DB claim governs execution | ⚠️ Retained custom job IDs suppress re-addition; delivery identity/cleanup must permit new prompts [B6] |
| Python 3.11+ application | ✅ Python AMQP clients exist; async client choice still open [R5] | ⚠️ Python clients exist in ecosystem; chosen client/group-mode support must be verified | ✅ Python package requires 3.10+ and uses asyncio [B1] |
| Keep retries, scheduling, cancellation and attempt count authoritative in DB | ✅ Broker can remain transport-only | ✅ Records can remain prompts; priority requires extra design | ⚠️ Avoid an independent business retry/scheduling lifecycle in BullMQ [B3] |

No product replaces our atomic DB claim or guarantees exactly-once external effects.
Built-in retries, delay, progress, and deduplication are not required transport
features: their business semantics already belong to the agreed DB design.
Equal-priority FIFO is not yet an accepted requirement. Queue FIFO concerns enqueue
order, not original submission age, and duplicates/retries complicate it.

## Important qualifications

### RabbitMQ

Quorum queues from 4.3 have 32 levels (0–31). Older 4.0–4.2 quorum behavior mixes
two urgency classes rather than enforcing strict ordering. Current docs describe
classic queues cycling among priority subqueues. Returned quorum messages use
return order rather than original priority. Consequently, RabbitMQ cannot receive
an unconditional strict-priority check across our outage/redelivery paths. [R1]

This is a contract issue to resolve, not permission to weaken our agreed ordering.
Choices include explicitly accepting a bounded redelivery exception, or designing
selection that retains strict priority; neither is accepted. Multiple priority
queues alone do not establish atomic highest-priority selection across workers.

Publisher confirms must be paired with routing validation: an unroutable publish
can still be confirmed. Do not mark outbox intent published just because a publish
call returned. A one-node Compose broker does not demonstrate HA. [R2, R6]

### BullMQ

Give every prompt an explicit positive priority. Lower values are more urgent;
zero/unset is served before positive priorities. Keep a reversible application
mapping once our valid range is selected. Equal-priority queue order is FIFO. [B2]

Manual fetch/complete operations can adapt BullMQ to early prompt retirement. If
used, completed means transport handoff finished, not business job completed. A
normal processor that wraps the whole handler follows a different acknowledgement
lifecycle. Transport stall handling must remain safe during uncertain DB access.
Python source exposes relevant methods, but pinned-version behavior needs a focused
integration check before selection is final. [B3, B7]

Do not use the stable DB job ID as an indefinitely retained BullMQ custom job ID:
that can suppress a later recovery/manual-retry/reconciliation publication. A
per-publication identity is a candidate, not an agreed protocol. [B6]

Current BullMQ also supports PostgreSQL; that is a separate backend comparison,
not evidence that Redis persistence rules apply to it. [B1, B4]

### Kafka

Kafka is useful when many consumers independently need retained/replayable events.
That capability is not a current QueueKit requirement. Traditional offsets are
partition progress markers. A later high-priority record cannot simply overtake
all earlier low-priority records through a priority setting. Multiple topics need
an application scheduling policy; partitions alone do not solve urgency. [K1, K2]

Do not dismiss current Kafka as lacking individual acknowledgements: share groups
now provide them. This does not remove the native-priority gap. Python share-client
support is not verified by this comparison. [K2]

## Recommendation awaiting discussion

Shortlist RabbitMQ and BullMQ; do not select Kafka for this assignment's strict
priority work-delivery requirement. This is an architecture judgment based on the
matrix, not a benchmark or an agreed technology choice.

RabbitMQ is the leading candidate for a transport-only role, conditional on
resolving returned-message ordering and selecting a valid priority range/version.
BullMQ is a credible priority-capable alternative, with more adaptation to keep
transport states/locks/retries separate from DB job authority. Neither is a full
unqualified match yet. No application implementation authorized.

Earlier proposed next discussion was RabbitMQ returned-message selection. User has
redirected to requirements first, followed by non-streaming alternatives. Returned-
message compatibility, equal-priority ties and retry waiting-age origin remain open.

## Official sources

- R1: [RabbitMQ priority semantics](https://www.rabbitmq.com/docs/priority).
- R2: [Acknowledgements and publisher confirms](https://www.rabbitmq.com/docs/confirms).
- R3: [Consumer prefetch](https://www.rabbitmq.com/docs/consumer-prefetch).
- R4: [Monitoring and queue counts](https://www.rabbitmq.com/docs/monitoring).
- R5: [Python tutorial](https://www.rabbitmq.com/tutorials/tutorial-one-python).
- R6: [Quorum queues](https://www.rabbitmq.com/docs/quorum-queues).
- K1: [Kafka introduction](https://kafka.apache.org/44/getting-started/introduction/).
- K2: [Kafka design, consumer/share groups and replication](https://kafka.apache.org/44/design/design/).
- B1: [BullMQ Python introduction](https://docs.bullmq.io/python/introduction).
- B2: [Prioritized jobs](https://docs.bullmq.io/guide/jobs/prioritized).
- B3: [Manual processing, locks and stalls](https://docs.bullmq.io/patterns/manually-fetching-jobs).
- B4: [Production persistence and eviction configuration](https://docs.bullmq.io/guide/going-to-production).
- B5: [Job getters and counts](https://docs.bullmq.io/guide/jobs/getters).
- B6: [Custom job ID deduplication](https://docs.bullmq.io/guide/jobs/job-ids).
- B7: [Python worker source](https://github.com/taskforcesh/bullmq/blob/master/python/bullmq/worker.py) and [job source](https://github.com/taskforcesh/bullmq/blob/master/python/bullmq/job.py).

## Focused selection sequence (2026-12-03)

User directs completion of durability, observability, ordering and performance
criteria, one question at a time with explicit agreement, followed by a small
non-streaming solution comparison against QT1–QT10. Final deliverables are agreed
technology/topology/version/client/configuration, a concrete delivery protocol,
requirement-to-protocol-to-verification mapping, and accepted limitations.
Documentation evidence is not runtime proof; proposed checks have not run.
Earlier recommendations are not decisions. Only additional mechanics needed for
that protocol are in scope; application implementation is not authorized.

### D1 agreement: preferred restart persistence with ephemeral fallback

Status: explicitly agreed with the user's qualification: local persistence is
preferred, not a hard technology-selection blocker.

Brief: relational persistence is required, but no broker replication, power-loss
zero-loss guarantee, or numerical recovery target is specified. Existing design
makes DB jobs/outbox authoritative and adds PENDING reconciliation for lost prompts.

Alternatives:
- Ephemeral transport: simplest storage setup, but each broker restart may lose
  accepted waiting prompts and depend on reconciliation for their return.
- Local persistent transport: preserve accepted waiting prompts across ordinary
  broker/container restart with retained storage and the selected product's
  persistence configuration. Adds a volume/configuration and restart verification.
- Stronger host-failure/replicated guarantees: extra synchronization/deployment
  complexity without an assignment requirement; not recommended.

Recommendation: local persistent transport. Do not promise broker HA or zero loss
on abrupt host/power failure, disk loss or volume deletion. This is a durability
criterion, not a promise that any candidate meets it; validate exact acceptance and
restart behavior after selecting configuration. DB/outbox/reconciliation still
provide repair paths; that repair can be delayed and duplicate prompts.

Agreement: prefer ordinary restart persistence with retained local storage. If the
best-fitting technology lacks it, an ephemeral queue is explicitly acceptable,
with lost prompts reconstructed from authoritative DB jobs through outbox/PENDING
reconciliation. Selection must identify use of this fallback and its recovery-delay
and duplicate-publication costs. Neither option adds broker HA or host-failure
zero-loss requirements. No technology selected. Publication acceptance,
retention/expiry, capacity/drop and unresolved-delivery mechanics remain separate.

### D2 agreement: publication acceptance

Status: explicitly agreed by the user.

QT6 already requires an observable acceptance outcome before marking outbox intent
published. The additional question is its strength, given D1's ephemeral fallback.
Recommend positive confirmation that the intended transport queue/storage accepted
the prompt under the selected configuration, including routing validation where
needed. A local client buffer or socket write alone is insufficient. Do not add a
universal per-message disk-fsync or replicated-commit requirement. Exact candidate
semantics must be documented and verified; acceptance is not execution or permanent
retention. Failure or uncertainty leaves intent outstanding for retry; duplicates
are tolerated. Loss after confirmed acceptance is repaired by PENDING reconciliation.

Alternatives: disk/replicated confirmation gives stronger failure coverage but
constrains technologies/configuration and can add latency/infrastructure without a
brief requirement. Treating mere local send as acceptance is simpler but fails QT6.
Cost of recommended level: confirmation/routing handling plus uncertainty retries;
accepted copies can still be lost under the documented durability limits.
Agreement: require transport-confirmed acceptance into the intended queue/storage,
without a universal per-message fsync/replication requirement. Exact product/client
confirmation and routing mechanics remain for selection.


### D3 agreement: retention and expiry

Status: explicitly agreed by the user.

The brief supplies no prompt expiry deadline. Low-priority work may wait indefinitely
under the accepted starvation policy; elapsed queue time does not cancel a DB job.
Recommendation: no intentional time-based expiry of waiting prompts or automatic
expiry/deletion of the queue while idle in the initial configuration. Retire each
prompt through the agreed delivery-disposition rules. This does not promise infinite
storage or retention after acknowledgement, nor change D1's accepted loss scenarios.

Alternative: finite prompt TTL can clean stale copies, but may also expire valid
waiting work, making reconciliation repeatedly republish it. Requires an arbitrary
TTL plus extra expiry/repair verification without a brief requirement. Mandatory
product retention limits, if encountered, must be surfaced for explicit exception
rather than silently treated as compatible. Delivery reservation/visibility or lock
timeouts are separate: they should restore unresolved delivery, not expire the job.

Cost: stale/duplicate prompts can remain until consumed; DB classification retires
unneeded deliveries. Capacity/drop behavior is the next question, not settled here.
Agreement: no intentional waiting-prompt or idle-queue expiry initially.


### D4 agreement: capacity and drop behavior

Status: explicitly agreed by the user.

The brief has no numerical backlog/capacity target. Recommendation: do not invent
an application queue-length limit or admission-control feature. Configure no
intentional overflow eviction/drop of accepted prompts. On resource pressure,
prefer explicit publication rejection or broker backpressure; publisher waits are
bounded, and rejection/timeout/uncertainty leaves outbox intent outstanding for
later retry. A timeout does not prove non-acceptance, so retries may duplicate.
API submission may still succeed when its DB job/outbox transaction is confirmed;
broker pressure alone does not reject durably persisted work under existing design.

Alternative: drop older/new prompts when full, then rely on reconciliation. This
can make publication appear healthy while repeatedly discarding valid waiting work;
adds repair churn and ordering complications. An application backlog quota/admission
policy introduces an arbitrary limit and endpoint behavior not required by the brief.
Neither is recommended. If a candidate has unavoidable drop/eviction behavior,
surface it for explicit acceptance rather than silently treating it as compatible.

Cost: pending jobs/outbox backlog can grow while transport is blocked; no unlimited
storage, zero-loss under resource exhaustion, or progress guarantee during sustained
exhaustion. Resource failure remains visible; accepted durability limits and
reconciliation still apply. Essential product settings will be chosen later.
Agreement: no intentional overflow drop/eviction, bounded publication waits and
retry through outbox, without an invented numerical capacity target.


### D5 agreement: unresolved-delivery recovery

Status: user explicitly chose unacknowledged delivery plus transport-managed
restoration after a configurable period, preferring reduced application complexity.

QT5 already requires pausing receives on DB outage and preserving unresolved prompts
without acknowledgement or execution absent confirmed DB ownership. Additional
selection criterion proposed: ordinary consumer crash/disconnection or abandoned
reservation must restore unresolved prompts to selectable transport work, using
connection cleanup or finite reservation/visibility/lock expiry and recovery logic.
This can be native or an explicit transport adapter mechanism; no new coordinator
or numerical recovery deadline is required. Configure away automatic terminal
transport failure/drop after repeated redeliveries, or supply an explicitly reviewed
recovery path; transport redelivery must not independently charge DB attempts.

Alternative: destructive receive with PENDING reconciliation as the sole crash
repair. Fewer reservation mechanics but every receive-before-claim crash loses its
prompt until reconciliation. Not recommended: existing QT4/QT5 favor explicit
individual retirement and recoverable unresolved deliveries. D1's ephemeral-storage
fallback permits storage loss/restart reconstruction; it does not by itself waive
ordinary consumer-disconnect recovery while transport state survives.

Cost: reservation/disconnection recovery logic and possible duplicate deliveries;
restore may wait for disconnect detection/lock expiry and dependency recovery.
A restored prompt still requires the normal DB claim/classification. If an uncertain
claim actually committed, only its confirmed owner may execute; other consumers
classify PROCESSING and retire their delivery, leaving DB lease recovery responsible
for an abandoned attempt. Transport redelivery is not business retry or lease recovery.
Ordering of restored prompts remains a separate unresolved QT2 question; agreeing
D5 does not accept a priority exception. Product/client mechanics and finite timeout
values will be chosen after comparison. No checks have run.
Agreement: keep unresolved deliveries unacknowledged, and use transport-managed
recovery after a configurable period to make them available to other workers for
normal DB claim/classification. Prefer built-in behavior over bespoke recovery
logic. Earlier restoration on detected disconnect is allowed; no mandatory minimum
invisibility period or exact recovery deadline is promised. Verify whether candidate
timeouts concern a live reservation, connection failure detection, or a recovery
scan; these are not automatically equivalent. Actual mechanism/settings remain open.
If the transport reservation is lost while DB resolution is pending, never send a
stale acknowledgement; exact handling belongs in the selected delivery protocol.
No priority/redelivery exception or permission to reclaim PROCESSING is agreed.


### O1 agreement: minimum queue statistics in health

Status: revised statistics proposal explicitly agreed; original dependency-check-only proposal was
not accepted. User correctly redirected to the brief's health-with-queue-statistics
requirement. Dependency checking alone does not satisfy that requirement.

Already agreed health response includes current DB job counts by status, outstanding
outbox-intent count, fresh worker counts by mode and broker ready depth where
supported, alongside dependency status. Do not reopen these existing agreements.

Proposed metric precision: transport ready depth counts execution prompts currently
available for selection across all configured work queues/priority levels, excluding
reserved/unacknowledged/in-flight deliveries. Copies count individually, including
duplicates or stale prompts awaiting DB classification; it is not unique jobs or
DB PENDING count. A sampled transport observation, not a global atomic snapshot.
If a component cannot be measured, do not label a partial sum as total ready depth;
return null plus reason (optional explicitly labeled partial details are not required).
Keep DB PENDING jobs and outstanding outbox intents distinct; the latter counts
publication-intent records not yet confirmed published, not unique jobs.

Recommendation: these existing fields are sufficient initially; do not additionally
require transport in-flight counts, throughput, latency, historical totals or a
management/monitoring stack. Ready-depth query should also establish authenticated
transport responsiveness and intended queue presence when possible, avoiding a
redundant probe. Exact product query/timeout remains for selection. Query failures
or unsupported metrics are null with explanation, never zero; preserve agreed 503
for failed/unknown required dependencies versus 200 degraded for missing statistics
when required dependencies are independently confirmed available. Unsupported ready
depth remains permitted by the existing contract; do not imply an all-null transport
section is itself successful measurement or automatically healthy.

Alternative: require additional reserved/in-flight counts; useful diagnostics, but
not necessary for the assignment and not equivalent to DB PROCESSING given early
acknowledgement. Dependency-only checks omit required statistics. No checks run.
Agreement: retain existing fields with the precise meanings above; no additional
transport metrics required initially. Product-specific read-only probes remain open.


### Ordering criteria discussion

Continue in [priority topic](05-priority.md#p1-agreement-application-priority-values)
for range/default and subsequent ties, receiving/reservations and redelivery rules.
O1 and D1–D5 do not select a technology or accept ordering exceptions.


### PF1 proposal: assignment-sized performance verification

Status: awaiting explicit agreement; not a benchmark result or test execution.

Brief specifies mock handler delays and meaningful behavioral tests, but no queue
throughput, latency percentile, backlog capacity, availability percentage or maximum
publication/pickup/recovery delay. Recommendation: no numerical performance target
is necessary for this assignment. Lease/retry/heartbeat defaults and configured
operation timeouts are protocol settings, not performance service guarantees.

Verify practical fit through small real-dependency scenarios on local Compose:
- Work drains to expected DB outcomes after publication with dependencies healthy.
- An awaiting mock handler does not prevent heartbeat/lease-renewal supervision;
  worker does not receive additional prompts while occupied.
- Controlled fresh/returned prompt mixes select by agreed priority, with concurrent
  workers judged by selection order and ownership, not completion order.
- DB/transport interruptions cause bounded operations and agreed pause/retry/
  recovery behavior; restoring dependencies permits progress through the protocol.
- Health collects required counts or explicit unknowns without an unbounded wait.

Record environment/configuration and observed outcomes; elapsed times may diagnose
problems but are not an invented benchmark gate. Use finite test-harness deadlines
to catch hangs, chosen from configured timers/scenario steps with margin, not as
public SLAs. Detailed scenarios belong in the final requirement/protocol/verification
table after selection; exact test seams/implementation remain unapproved.

Alternative: add load generators, percentile targets or large-backlog benchmarks.
Useful for a real capacity requirement, but none is supplied; adds work and arbitrary
pass/fail numbers. Cost of recommended scope: does not establish maximum sustainable
load, production capacity, tail latency or HA. No checks proposed here have run.
Pending question: agree to behavioral/responsiveness verification with real selected
dependencies and no numerical performance target or dedicated load-test project?


#### PF1 clarification: assignment-required tests

User redirected to examining scenarios against the explicit required tests. Re-read
PDF page 6, Technical Requirements / Must Have. Exact list:

> At least 6 meaningful tests:
> - Job submission and retrieval
> - Job completion flow
> - Job failure and retry
> - Cancellation
> - Idempotency
> - Priority ordering

Proposed work-draining scenario overlaps completion; priority scenario overlaps
priority ordering; interruption/recovery may support failure/retry but does not by
itself verify exponential retry behavior. Submission/retrieval, cancellation and
idempotency were not covered explicitly by PF1. Heartbeat responsiveness, receive
capacity, dependency outage/recovery and health-statistics checks are additional
protocol verification candidates, not extra tests explicitly named in this list.
No test scope/seams or PF1 agreement inferred; no tests run. Continue by distinguishing
six required behavioral areas from any focused checks needed to verify the selected
queue protocol, avoiding a separate performance project.


#### PF1 refined proposal after required-test comparison

User acknowledged the exact test list/comparison with “ok”; this is not explicit
acceptance of the earlier broader PF1 proposal. Refined recommendation: retain all
six assignment-required behavioral areas as the baseline; incorporate selected
protocol checks into those scenarios where useful, adding focused scenarios only
where necessary to verify agreed delivery guarantees (e.g. uncertain publication,
consumer loss/redelivery or capacity-aware receiving). Final mapping after selection
will distinguish required test areas from additional protocol evidence; no fixed
extra test count or independent monitoring/load project. No numerical performance
target needed; harness deadlines bound tests, not public service guarantees.
Cost: real-dependency failure scenarios need controlled setup and may add checks;
limitation: no production capacity/latency/availability certification. Exact test
seams and executable test implementation remain unapproved; none have run.
Agreement: user explicitly accepted this refined scope and no numerical target.
All six required areas remain baseline; focused protocol checks supplement them.
No executable tests/checks have run and exact seams remain unapproved.


## Current non-streaming comparison after criteria agreement

Status: research and architecture evaluation, not user-selected technology. Official
sources checked 2026-12-03. This supersedes the earlier RabbitMQ-leading shortlist:
P4 now explicitly requires strict priority for returned prompts. Native features
are not mandatory, and below are complete candidate solution shapes, not claims
that default installations satisfy every requirement. No runtime experiments run.

### Candidate solution shapes

- **R: RabbitMQ + aio-pika:** one durable priority queue, persistent messages,
  publisher confirms plus routing checks, capacity-gated pull/manual ack. Current
  docs (4.4) describe strict quorum priorities from 4.3 but returned-message
  exceptions; classic cycling is also not unconditional strict selection. Thus this
  straightforward native solution does not satisfy P4/QT2. Three queues plus
  sequential checks cannot fix cross-queue arrival races; a coordinated atomic
  selector would be additional infrastructure/logic, not a free broker capability.
  Sources: [priority](https://www.rabbitmq.com/docs/priority),
  [confirms](https://www.rabbitmq.com/docs/confirms),
  [async client](https://docs.aio-pika.com/quick-start.html).
- **B: BullMQ Python + Redis:** one logical prioritized queue, explicit positive
  priority mapping (4 minus application priority), manually gated fetch and early
  transport completion without fetching next; unique per-publication identity,
  persistent Redis volume/AOF and noeviction. Business retries remain in DB. Manual
  lock/stall handling, eventual terminal stall behavior and restoration priority
  need pinned Python implementation validation. Default stalled handling is not
  an unqualified pass. Current repository recovery script routes stalled prompts
  into wait; strict priority must not be inferred from fresh-priority support.
  Sources: [Python](https://docs.bullmq.io/python/introduction),
  [manual fetch](https://docs.bullmq.io/patterns/manually-fetching-jobs),
  [priority](https://docs.bullmq.io/guide/jobs/prioritized),
  [stalls](https://docs.bullmq.io/guide/jobs/stalled),
  [recovery script](https://github.com/taskforcesh/bullmq/blob/master/src/commands/moveStalledJobsToWait-9.lua),
  [IDs](https://docs.bullmq.io/guide/jobs/job-ids),
  [counts](https://docs.bullmq.io/guide/jobs/getters).
- **D: Redis + redis-py asyncio + three priority lists:** per-publication ID/body
  metadata, lists for application priorities 3/2/1, reservation token/deadline records.
  A bounded Lua operation checks lists highest-first, moves one prompt into reserved
  storage and records its deadline atomically. Individual token-checked retirement;
  a recovery operation returns expired reservations to their original priority list.
  Recovery must be invoked by supervised application logic; Redis key expiry alone
  does not restore list entries. This can satisfy strict selection at the script
  execution point, including concurrent workers/publications, if implemented and
  verified correctly. Plain destructive BLPOP lacks recoverable reservation; separate
  high-to-low reads have an arrival race. Script atomicity is not rollback on script
  errors: preconditions/resource-failure handling also need design. AOF/volume,
  noeviction, no TTL/trimming of work, bounded calls, sum of ready-list lengths.
  Sources: [atomic Lua](https://redis.io/docs/latest/develop/programmability/eval-intro/),
  [BLPOP](https://redis.io/docs/latest/commands/blpop/),
  [persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/),
  [eviction](https://redis.io/docs/latest/develop/reference/eviction/),
  [async client](https://redis.readthedocs.io/en/stable/examples/asyncio_examples.html).
  This is a credible multiple-queue solution, but costs custom reservation/recovery
  machinery and is less aligned with the user's preference for built-in recovery.
- **S: beanstalkd + aiostalk:** one application tube, reverse priority mapping,
  reserve only at capacity and delete only the received transport ID after DB
  resolution. TTR supplies configurable reservation recovery. Proposed broker version
  is 1.13; client candidate is aiostalk 1.3.1, whose PyPI metadata lists Python 3.11
  and asyncio usage. Binlog on retained volume supplies local persistence. Explicit
  timeouts/serialized connections and connection discard after uncertain protocol
  reads are necessary adapter work, not a second business lifecycle.
  Sources: [tag](https://github.com/beanstalkd/beanstalkd/tags),
  [protocol](https://github.com/beanstalkd/beanstalkd/blob/v1.13/doc/protocol.txt),
  [binlog configuration](https://github.com/beanstalkd/beanstalkd/blob/v1.13/doc/beanstalkd.1),
  [aiostalk package](https://pypi.org/project/aiostalk/1.3.1/),
  [client source](https://github.com/koodaamo/aiostalk/blob/master/aiostalk.py).

### QT1–QT10 assessment of these complete shapes

“Conditional” identifies adapter/configuration/protocol work, not a verified pass.

| Criterion | R: RabbitMQ native priority | B: BullMQ/Redis | D: Redis three lists | S: beanstalkd |
| --- | --- | --- | --- | --- |
| QT1 ID/priority | Body and property | Data and explicit mapping | Metadata/list placement | Body and reverse mapping |
| QT2 fresh + returned strict priority | Native shape conflicts | Recovery path unresolved; cannot mark pass | Conditional on atomic selector + original-list recovery | Strong fit: returned work uses ready heap; source comparator orders priority then ID |
| QT3 independent gated workers | Pull gate needed | Manual fetch and no fetch-next needed | One reservation script only when idle | One reserve only when idle |
| QT4 individual early retirement | Individual manual ack | Transport completion after DB claim | Token-checked retirement script | Delete specific received transport ID |
| QT5 unresolved recovery | Unacked disconnect recovery; ordering conflict remains | Lock/stall handling and terminal limits need adaptation | Explicit expiry/recovery logic required | Built-in TTR/disconnect recovery; resource exceptions need handling |
| QT6 confirmed acceptance | Confirms + routing validation | Successful backend add, exact pinned behavior needed | Positive publication script result; uncertainty retries | Positive insertion response; reject non-success outcomes |
| QT7 repeated prompts | Copies coexist | Per-publication IDs avoid retained-ID suppression | Unique prompt IDs, not DB job ID as dedupe key | Fresh puts create distinct transport copies |
| QT8 DB authority | Natural transport role | Must prevent business retry/state duplication | Keep scripts transport-only | Keep scheduling/retry/attempt authority in DB |
| QT9 async Python | aio-pika | Python asyncio, pinned adaptation unverified | redis-py asyncio | aiostalk asyncio; exact release/dependency check remains |
| QT10 local Compose | One broker service + volume | Redis service + volume | Redis service + volume, custom adapter/recovery | One broker service + binlog volume; image/build pin remains |

For S, source inspection supports returned-priority inference:
[return/timeout paths](https://github.com/beanstalkd/beanstalkd/blob/v1.13/prot.c)
reinsert into the ready heap, whose
[comparator](https://github.com/beanstalkd/beanstalkd/blob/v1.13/job.c)
uses priority then transport ID. This is source evidence, not runtime proof.
Allocation failure during return can bury a copy; that resource-failure exception
needs an explicit repair path through existing PENDING reconciliation and must not
be hidden. No new DLQ feature is selected. No ready-message expiry intended; stats
provide ready count separately from reserved work. Empty unreferenced tubes are
automatically removed/recreated: narrow D3 exception now explicitly accepted below.

Durability/health/performance evaluation: R can provide persistence/metrics but fails
ordering as shaped; B needs persistence/noeviction and counts including prioritized
work plus more lifecycle adaptation; D makes priority flexible but owns transport
recovery/correctness; S favors built-in delivery mechanics with binlog persistence
and direct stats, subject to empty-tube exception and client release validation.
All retain DB/outbox/reconciliation and the agreed six-test baseline plus focused
protocol evidence; no throughput/latency/capacity/HA targets or tests are invented.

### First comparison recommendation and narrow compatibility question

Recommendation: investigate/finalize S first as the simplest promising transport fit;
keep D as a strict-priority fallback. B is not rejected as impossible, but requires
more adaptation and pinned recovery verification; R's simple native shape conflicts
with explicit criteria. This is a recommendation, not technology/topology acceptance.

Agreement: user explicitly allows automatic deletion/recreation of an empty,
unreferenced queue definition, while preserving the ban on expiring waiting prompts.
This changes the literal idle-queue-definition rule, not job durability. Recreating
references is connection setup, never a /health side effect; exact absent-tube health
semantics still need settling if S proceeds. Alternative is insist on permanent
queue definitions and prefer another solution or add reference-keeping machinery;
the latter adds complexity without protecting waiting work. The narrow empty-definition
exception is accepted; no technology selected.

Exact client wheel/dependency validation remains outstanding: package metadata and
current source read, but network sandbox prevented downloading the 1.3.1 wheel via
local Python; master source is not falsely asserted to equal that release. Final
client/configuration agreement must not claim this verification has completed.


### RabbitMQ clarification: one known conflict, not nine proven passes

User asks whether RabbitMQ is only one requirement short. Answer: for the evaluated
single native-priority quorum queue shape, QT2/P4 strict priority across returned
prompts is the principal identified semantic conflict. This is one requirement
category, with consequences on the required disconnect/unresolved-delivery path;
not an optional FIFO tie detail or a proof all other requirements are satisfied.
Current official priority/confirms/quorum docs rechecked. Native classic cycling
is not an unconditional alternative. No runtime tests run.

Other criteria look supportable with configuration and adapter protocol: durable
queue/persistent messages/volume; confirms plus routing checks; capacity-gated manual
receive/individual ack; no TTL/auto-delete/intentional overflow loss; delivery-limit
settings/recovery path; async Python client and health metrics. Exact versions,
client APIs, timeout behavior and outage/recovery scenarios remain unselected and
unverified as a complete deployment. Those are outstanding validation/configuration,
not additional demonstrated product incompatibilities.

Counting failed rows is not the choice criterion: one hard ordering mismatch can
matter more than several small adapter tasks. RabbitMQ remains credible if a complete
selection adaptation meets the contract, or if user explicitly accepts a narrow
priority exception after reviewing its behavior/cost. Neither has been agreed.
The Beanstalk recommendation is provisional, not a final RabbitMQ rejection or a
claim Beanstalk has no remaining caveats. No ordering exception inferred from query.
Next discussion follows user interest: explain returned-message conflict and possible
complete RabbitMQ approaches before final selection if requested; do not force a
technology choice from a capability-count table.


### User direction: prioritize RabbitMQ evaluation

User favors RabbitMQ for routing flexibility, ease of setup and learning material,
and wants to tackle priority. Treat this as candidate preference and authorization
to investigate complete RabbitMQ solutions, not explicit final technology/version/
topology selection and not permission to weaken QT2/P4. RabbitMQ now leads the
investigation; previous Beanstalk-first recommendation is superseded as next agenda.

Rechecked official priority, confirms, quorum and broker-semantics documentation.
Routing chooses destination queues, while priority selection chooses the next
available prompt: routing flexibility alone does not prove strict dequeue behavior.
Three queues with successive high/medium/low reads leave an arrival race; AMQP
transactions do not make consuming/getting transactional or supply atomic selection
across queues. Source: [broker semantics](https://www.rabbitmq.com/docs/semantics).

Candidate direction worth examining: a single strict-priority quorum queue plus
explicit normalization of redelivered prompts. Instead of claiming an unresolved
returned prompt immediately, preserve its ID/priority, republish a fresh copy,
confirm intended-queue acceptance and then acknowledge only the original delivery.
On uncertain publication do not retire the original; duplicates remain DB-safe.
This is only a research hypothesis, not an accepted protocol or a demonstrated
solution. Must verify redelivery flag behavior, fresh enqueue priority, multiple
workers, confirmation/ack failure, repeated crashes and priority of recovery traffic.

Crucial contract issue: retrieving a returned low-priority prompt for normalization
can still occur before higher-priority work. Calling that housekeeping rather than
execution selection would require explicitly refining P3/P4; current priority-at-
reservation and returned-selectable-work wording must not silently be reinterpreted.
Alternatively retain existing literal scope and reject this adaptation. No conclusion
that normalization meets QT2/P4 is recorded. Custom broker selection/coordinators
would add complexity and must be justified against assignment scope before choosing.

Current next discussion: explain the fresh-versus-returned path and the smallest
credible RabbitMQ adaptation, with exact contract/cost surfaced before approval.
No technology selected, protocol accepted, or checks run in this turn.


### Returned-message frequency and proposed failure-path exception

User asks whether returned messages are probably around 1%. No such percentage is
established by assignment, official documentation or local measurement. Frequency
is workload/failure dependent; denominator could mean delivery attempts, unique
jobs, or ordering inversions, and these are different quantities. Healthy execution
need not return prompts, but dependency/reconnect events can cluster redeliveries.
Sources rechecked: [automatic requeue](https://www.rabbitmq.com/docs/confirms#automatic-requeueing),
[timeouts](https://www.rabbitmq.com/docs/quorum-queues#consumer-timeout),
[priority exception](https://www.rabbitmq.com/docs/priority#redelivery-of-returned-messages).

Architecture-specific distinction: acknowledged prompts are retired before handler
execution. A mock webhook failure (20% simulated) uses DB SCHEDULED/backoff/outbox
and fresh publication; it is not 20% broker redelivery. Likewise a crash after ack
uses DB lease recovery, not that old queue copy. Crash/disconnect before ack, lost
ack, or timeout during unresolved DB access can cause broker redelivery. Early ack
reduces exposure duration, but is not evidence of a measured low percentage.
Not every redelivery produces an inversion: competing priorities must be available
and transport return ordering must change the choice. Burst effects cannot be bounded
by an invented long-run percentage.

New recommendation for discussion given user's RabbitMQ preference and assignment
scope: consider native quorum strict priority for ordinary fresh queued prompts,
with an explicitly documented exception for broker-returned deliveries. Keep DB
claim/lease safety, individual ack, capacity gating, original stored priority and
DB retry priority unchanged; no application retry boost. Cost: returned low-priority
work may be selected before available higher-priority work; no bound on number or
duration of inversions is claimed. Alternatives are retain P4 and validate a complete
strict-priority adaptation/other transport, or add returned-copy normalization with
more protocol and scope complexity. Exception is the simplest RabbitMQ protocol if
accepted; not automatically compliant with a literal unconditional reading of the
brief's priority requirement, and final verification must demonstrate and report it.

Status: proposal only. Existing QT2/P4 still require strict returned-priority until
explicit agreement. User's frequency question is not acceptance of relaxation or
technology selection. No checks run. Pending question: accept this recovery-path
priority exception to favor a simpler RabbitMQ solution, without any 1% claim?


## Agreement: RabbitMQ with returned-message priority exception

User explicitly accepts the proposed returned-message priority exception and chooses
RabbitMQ. This supersedes P4's unconditional strict returned-priority requirement
and the pending-exception status above. Product selected; queue type/topology,
versions, Python client, essential configuration and concrete protocol still need
explicit agreement. No application implementation or runtime checks authorized/run.

Chosen behavior: native priority for ordinary fresh queued prompts, allowing broker
return/redelivery ordering to depart from base priority during recovery. Lower-priority
returned work can precede higher-priority available work. Do not add normalization,
custom atomic selector or extra queues merely to restore strict returned ordering.
Non-preemption, capacity gate, database authority, original stored priority,
DB retry backoff/publication, claims/tokens/leases and duplicate tolerance stand.
No application retry boost. This is an accepted limitation against a literal
unconditional reading of the assignment's priority sentence, to disclose in submission
and demonstrate in focused verification. No claim of full strict recovery ordering.

Reasons: transport-oriented fit and RabbitMQ learning/setup/routing ecosystem favored
by user; avoiding extra recovery-selection machinery. Alternatives not selected:
Beanstalkd was a promising strict transport but requires another ecosystem/client
validation; Redis three-list design adds custom atomic reservation/recovery logic;
BullMQ adds transport job/lock/stall adaptation around DB business authority. These
are assignment-fit judgments, not claims alternatives are impossible or inferior
in all contexts. Previous Beanstalk-first recommendation is superseded.

User expects sub-percent/up-to-1% returns in ordinary networking. Record that solely
as an unmeasured hypothesis, not a design assumption, maximum, verified product claim
or acceptance threshold. “Normal networking” has no quantitative failure rate here;
worker/channel failures and DB-outage reservation timeouts also matter. We accept
the exception regardless of an unproven frequency; no promised bound on return rate,
ordering-inversion rate or duration. No numeric performance target added.

### T1 agreement: minimal RabbitMQ starting topology

Status: explicitly agreed as the starting topology; configuration tuning may follow.

Recommend one RabbitMQ service/node in local Compose, one durable shared quorum
work queue, all three application priorities in that queue, and a retained data
volume. Need 4.3+ strict ordinary quorum priority; recommend current supported patch
4.4.1 for later version agreement. Client candidate aio-pika 10.2.3 for later client
agreement; official metadata lists Python 3.11+/asyncio. Versions researched but not
selected as part of the product agreement.

Quorum queue initial member count can be 1; this is a local durable queue with no
broker HA. Source recommends 3 members for fault tolerance, not an assignment
requirement. Native priority needs no three-queue selector. Classic queue cycling
is not chosen because it changes ordinary-priority behavior too, beyond accepted
returned-message exception. Replicated 3-node broker topology adds unnecessary
infrastructure for the assignment. Essential publish/receive/ack/health settings
will follow; this question does not implicitly select them.

Sources checked 2026-12-03:
- [RabbitMQ versions/support](https://www.rabbitmq.com/release-information): 4.4.1
  released 2026-11-16, current 4.4 supported series.
- [Quorum group size](https://www.rabbitmq.com/docs/quorum-queues#controlling-quorum-queue-group-size):
  positive member count up to cluster size; 3 members recommended for fault tolerance.
- [Priority](https://www.rabbitmq.com/docs/priority): quorum strict ordinary priority
  from 4.3, with accepted returned-message caveat; classic cycling distinction.
- [aio-pika package](https://pypi.org/project/aio-pika/): 10.2.3, Python 3.11+, asyncio.

Cost: quorum queue machinery on one node without replication benefit, plus a broker
service and volume; buys required ordinary-priority behavior and transport mechanics
without a custom selector. Restart persistence still needs verification; no HA claim.
Agreement: one local RabbitMQ node/service, one durable shared quorum work queue
for all priorities/workers, retained data volume. User accepts this as a starting
point, with configuration optimization later. No cluster/HA or additional queues
selected. Tuning does not silently change agreed ordering/durability/ownership
contracts; behavior-changing proposals still need explicit agreement.

### Fresh-session handoff

Current user direction (supersedes discussion order below): delegate essential
RabbitMQ delivery/configuration choices to the future implementation/spec agent
session. They remain required follow-up work under the agreed transport contracts,
not resolved or waived. PENDING delivery-loss repair is now explicitly deferred
to its dedicated backlog, not a prerequisite for that session.
This delegation does not authorize implementation in the present session.

User requested documentation now and will open a fresh session for next questions.
No further design question presented this turn; nothing awaits an answer from this
turn. Next planned discussion: pinned RabbitMQ version and Python client/version,
then essential configuration, one question at a time. 4.4.1 and aio-pika 10.2.3 are
researched candidates, not accepted pins; reverify official versions as needed.
Then settle concrete publication/confirmation/routing, gated receive and reservation
recovery, claim/uncertain-commit serialization, individual ack and safe ack failure,
DB outage/disconnect behavior, and integration with existing retries/recovery/
reconciliation. Resolve only mechanics needed for coherence, not unrelated schema/API
questions. Finish requirement-to-protocol-to-verification table including six required
test areas, focused failure cases, observed expected results and accepted exceptions.
Historical follow-up superseded by the scope override above: PENDING repair
is deferred; its incomplete protocol is not required for initial delivery. Exact probe/settings/timeouts remain open. No tests/checks
have run; documentation/source research is not runtime proof. Design/documentation
only; application implementation remains unauthorized.


## Spec 00 implementation configuration

Selected RabbitMQ 4.4.1 / aio-pika 10.2.3 after current release verification;
identical 1–3 priority mapping, durable quorum declaration, disabled delivery limit,
reject-publish overflow and persistent mandatory confirmed publication. See
[tooling record](../specs/00-tooling.md) for reasons and smoke evidence. Retained
single-node volume and accepted returned-message exception stand. Application
receive/claim/reconnection and unresolved-delivery timeouts remain later work.


## Spec 01 protocol acceptance and implementation (2026-12-03)

User accepted D1–D9 and the proposed real HTTP/persistence/transport seams and
requested implementation, superseding historical unaccepted-protocol statements
for this milestone. aio-pika uses non-robust connections, an idle-only basic.get and no prefetched waiting buffer. Persistent mandatory positive confirms precede marking. An ambiguous ack is not safely replayable with this client; close recovers unresolved tags. One publisher selects up to 20 intents with bounded send/backoff.
See [concrete protocols](../specs/01-submit-and-complete.md#implementation-authorization-and-concrete-protocols-2026-12-03)
for defaults/interfaces and [current system design](../system-design.md#spec-01-implementation-and-accepted-protocols).
Later feature implementation remains outside this acceptance.

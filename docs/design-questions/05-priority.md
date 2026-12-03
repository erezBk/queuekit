# Priority ordering

## Requirement and existing constraints

The assignment requires higher-priority jobs before lower-priority jobs; higher
numbers mean more urgent. Separate workers pull job-ID prompts and atomically claim
PENDING work in the database. Queue transport and outbox publication are separate,
so broker-visible work need not equal all eligible DB work. No ordering mechanism
has been selected.

## Agreement: priority affects next pickup, without preemption

Status: explicitly agreed by the user.

Prioritize the next job selected for an available worker. A higher-priority arrival
does not interrupt or cancel an already claimed/running job. Example: low-priority A
is running, low-priority B is waiting, high-priority C becomes ready; finish A, then
select C before B when both are selectable. With multiple workers this concerns
selection, not guaranteed handler start/completion order. Already selected/reserved
work and prefetch must be addressed when choosing the mechanism.

Non-preemptive execution avoids pause/checkpoint/cancellation machinery for every
handler and avoids repeating external actions merely to serve a more urgent job.
Cost: a high-priority arrival waits for an execution slot; sustained high-priority
traffic can starve low-priority work. Preemption and fairness/aging are not selected
by this proposal and remain possible extensions.

Important next question, not resolved: does ordering cover all eligible DB jobs,
including unpublished outbox work, or only prompts available to dequeue? A
broker-only implementation cannot automatically enforce priority against unpublished
higher-priority jobs. Do not silently weaken the brief to broker-local ordering.
FIFO ties, retry position, priority range/mutability, and exact transport/DB mechanism
remain open. No implementation authorized.

## Direction: prioritize outbox publication without faster polling

User specified retaining the polling cadence and ordering publication by descending
job priority. Record this as the chosen publication direction; numeric polling
cadence, batching and ties have not been selected. Order the eligible outstanding
publication candidates before taking a bounded batch; sorting only a preselected
arbitrary batch would not prioritize the whole candidate set. Exact SQL remains open.

Clarification presented: publication order alone cannot reorder low-priority prompts
already in the queue. A priority-aware dequeue mechanism is still needed if newer
high-priority arrivals should overtake queued low-priority work. Also, until the
next publication poll, a lower-priority queued prompt may be claimed while a higher-
priority PENDING job exists only in DB/outbox. This is different from interrupting
already claimed work. Unchanged polling plus broker-local ordering does not imply
strict highest-priority selection across all DB PENDING jobs.

Agreement: user explicitly accepts normal publication visibility delay. Priority
applies separately to outstanding outbox candidate selection and messages available
in the queue; it does not require global highest-priority selection across all DB
PENDING jobs. Queue dequeue must prefer higher-priority available prompts. Concrete
transport, reservation/prefetch settings and equal-priority ties remain open.

## Discussion: starvation and priority aging

Status: user raised starvation and suggested time-based promotion; no fairness
policy agreed. This redirects discussion before equal-priority ties.

Strict priority can indefinitely postpone low-priority work if higher-priority jobs
continuously occupy available capacity. This is a workload-dependent policy concern,
not evidence of how often it occurs in this assignment. If traffic subsides, low
priority jobs can drain. Aging gives waiting work increasing effective priority,
while preserving submitted base priority. Example only: gain one level per minute,
capped at a configured maximum; once tied, oldest-waiting-first can prevent fresh
high-priority arrivals repeatedly overtaking it. No range, interval or cap agreed.

Aging intentionally allows old low-base-priority work ahead of new high-base-priority
work. It changes the previously agreed base-priority ordering contract and requires
explicit acceptance. It provides no absolute execution deadline if capacity is
insufficient or handlers fail to release slots. Updating only a DB field cannot
reorder existing queue prompts; both publication and dequeue mechanisms must support
the effective ordering, potentially with recalculation or another scheduling design.
Age should concern eligible waiting, not scheduled backoff or handler runtime;
exact PENDING-episode/retry and duplicate-message rules remain open if selected.

Alternative: weighted service across priority classes reserves opportunities for
lower classes, trading strict priority for fairness without time-based promotion.
This is not selected either. Recommendation given assignment budget: strict priority
initially, document starvation and defer aging as a more-time improvement. This is
awaiting user input, not an agreed deferral or rejection of the suggestion.

### Agreement: defer aging

User explicitly chose to defer priority aging and retain a note. Initial policy is
strict base-priority ordering within the already agreed outbox/available-queue
scope, accepting possible low-priority starvation under sustained higher-priority
load. No time-based promotion or weighted fairness initially. Aging is a more-time
improvement, not current implementation scope; exact rules/mechanism remain undesigned.

## Discussion: should retries outrank fresh work?

Status: user suggested retries may deserve the greatest priority weight; not agreed.
Keep retry eligibility (existing 30/60s backoff) separate from selection priority.
Failed work is not necessarily more business-urgent or closer to completion; only
batch has a durable prefix checkpoint. Retry-first across all priorities would let
a low-priority failing job overtake a new urgent job, changing agreed strict base-
priority ordering. Three attempts bounds each cycle but not aggregate retry load.

Options presented: (1) all retries first, aiding completion of previously attempted
work but letting failures dominate fresh urgent traffic; (2) base priority first,
retry-first only at equal priority, preserving urgency classes but favoring failures
within them; (3) preserve base priority with no retry boost, treating a ready retry
as another eligible opportunity. Recommendation: option 3 for initial scope.
Manual retry already preserves stored priority; that does not alone settle an
effective retry boost. No retry-priority choice made. Equal-priority age origin
and FIFO guarantees remain a separate next question; no tie rule selected here.

### Direction: configurable scheduling policy UI

User noted retry preference is use-case dependent and expressed interest in a
configurable policy with an impressive UI. Captured as a candidate future enhancement
in [policy UI](../nice-to-have/scheduling-policy-ui.md); no implementation or policy
default accepted. Proposed product direction: show how a sample backlog changes
under each policy rather than expose unexplained switches. Runtime changes require
consistent publication/dequeue semantics, especially for already queued prompts.
Question awaiting input remains the initial retry policy; recommend unchanged base
priority and no boost for the assignment. No agreement inferred from enthusiasm.

### Agreement: no retry boost initially

User explicitly accepted retaining original priority without a retry boost. Retry
eligibility still follows agreed backoff; equal-priority ties remain open. Manual
retry also preserves original priority with no special boost. Configurable policy
and UI ideas remain future work, centralized in [UI ideas](../ui-ideas.md) for
frontend planning. No runtime configurability or frontend implementation authorized.

## Follow-up: queue technology learning

User redirected the next discussion from equal-priority ties to queue education
and a verified requirements comparison. See [queue technology](06-queue-technology.md).
At that point no technology, priority range, FIFO tie rule, or redelivery-ordering
exception was agreed; P1 below now settles application priority values. The RabbitMQ returned-message caveat must be resolved against strict
priority; it must not silently change the agreed contract.


## P1 agreement: application priority values

Status: explicitly chosen by the user with range corrected to 1–3.

Brief requires a priority level, higher numbers more urgent, but specifies neither
range nor default. User chose integer 1–3, default 1 (1 low/default, 2 medium, 3 high),
instead of the proposed 0–2/default 1.
Reject values outside the range rather than clamp. Keep application values distinct
from transport representation. Selected adapter must map all three values without
collapsing distinct levels or reversing urgency; exact mapping waits for technology
selection. DB/outbox use original application priority; retries preserve it.

Alternatives: 0–9 (or a wider range) gives finer ranking but the brief has no need
for it; more priority queues may be necessary in a multiple-queue design. Unbounded
integers permit arbitrary rankings but complicate mapping to finite-level transports.
Three levels are sufficient to demonstrate priority while preserving both native
and multiple-queue approaches. Cost: only three urgency classes; callers cannot
express finer ranking. This is an agreed application contract, not a broker limit.
No configurable range or new priority-edit endpoint proposed. Tie policy and
receiving/redelivery semantics remain separate questions.
Agreement: integer priorities 1–3, default 1. User prefers avoiding zero to reduce
confusion with null/false-like values. Python clarification: None == 0 is false,
but both are falsy; explicit validation avoids truthiness-based conflation. Detailed
JSON coercion/null error responses remain for API validation design; no implicit
null-to-zero behavior is authorized. Exact transport mapping remains open.


## P2 agreement: equal-priority ordering and retry position

Status: transport tie policy agreed after clarification; outbox tie-break remains proposed.

Brief requires ordering between different priorities, not a FIFO tie guarantee.
Recommendation: no guaranteed order among equal-priority prompts. Use ordinary
transport ordering where available, without custom FIFO restoration or original-age
sorting. Retries retain their base priority and re-enter as fresh publications when
eligible; no entitlement to their original submission-age position. Duplicate or
redelivered copies may have different positions; existing old copies can still claim
current PENDING work under agreed job-ID semantics. None of this relaxes priority
between different levels, including the still-open redelivery question.

Alternative: require FIFO by transport insertion order for ordinary fresh prompts,
then define explicit exceptions for redelivery/duplicates; adds a tie contract to
verify without a brief requirement. Strict oldest-original-job-first is stronger
still: retries/republished copies would need original-age ordering support across
transport and outbox. Not recommended for this assignment.

For outbox reproducibility propose priority DESC then intent creation order with a
stable unique-ID tie-break; exact schema/SQL remains open. Retry/reconciliation
creates a new intent, rather than inheriting original job age. This deterministic
publisher tie rule does not imply global enqueue/claim/start/completion FIFO.
Cost: equal-priority jobs can overtake one another; no equal-priority fairness or
maximum-wait guarantee. Existing starvation limitation is unchanged.
Pending question: accept no guaranteed equal-priority order, with no original-age
advantage for retries and deterministic outbox tie selection as above?


### P2 clarification: expected FIFO versus required FIFO

User asks whether normal transport ordering will probably be FIFO. No agreement
to P2 inferred. Clarification: FIFO for ordinary equal-priority enqueue/dequeue is
a reasonable expectation to check in candidate documentation/tests, not an inherent
guarantee of the word transport. Enqueue order is not original DB submission age,
DB claim commit order, handler start or completion order across workers. Returned
copies and retry/reconciliation publications need separate treatment. Example:
equal-priority A then B accepted by transport; ordinary FIFO selects A then B, but
worker B may commit/start/finish first. A fresh retry publication has its new enqueue
position, while a surviving older copy may still claim current PENDING work.
Recommendation unchanged: accept normal FIFO where supplied without adding an
application-level equal-priority FIFO guarantee/restoration mechanism. Product-specific
FIFO claims remain for official-documentation verification; no new research/checks
run in this clarification. Exact question awaiting agreement: is FIFO as normal
transport behavior sufficient, without guaranteeing tie order across redelivery,
duplicates/retries or concurrent DB claims? Proposed outbox tie rule also remains
unaccepted. Higher-versus-lower priority requirement is unchanged.


### P2 agreement after clarification

User explicitly accepted built-in FIFO where provided, without custom restoration
or an application equal-priority FIFO guarantee across retry, duplicate, redelivery
or concurrent claim paths. Retries keep base priority, with no guaranteed original-age
position; surviving old copies retain existing job-ID semantics. Higher-versus-lower
priority requirement is unchanged. The separate outbox intent-age/ID tie-break was
not part of the final confirmation question and remains a proposal, not an agreement.

## P3 agreement: capacity-aware receiving and reservations

Status: explicitly agreed by the user.

Existing agreements: one active handler per worker process; acknowledge after DB
claim and before execution; higher priority applies to next selection, not preemption.
Recommend one receive/resolution at a time, only when the worker can immediately
claim and execute a job. No speculative receive, local waiting-job buffer or next
receive while executing, paused for DB outage, or draining. An unresolved delivery
occupies the receive slot until safely resolved or its reservation is lost; selected
protocol must handle lost reservations without stale acknowledgements. Unneeded
prompts can be classified/retired and then the idle worker receives again.

A received prompt is already selected/reserved, so a later higher-priority arrival
does not displace it. Selection is the atomic transport selection/reservation point,
not the later DB claim commit. Concurrent workers may commit/start/finish in a
different order; no global claim-commit/start/completion order is promised. This
makes precise the already agreed non-preemptive selection scope; does not permit
choosing a lower-priority prompt when a higher-priority prompt was selectable at
that selection point. Multiple-queue protocols must justify that selection point.

Alternative: prefetch/buffer several prompts improves overlap but hides waiting
low-priority work from later urgent arrivals. Prefetch limiting alone is insufficient
with early acknowledgement: retiring one prompt can free transport credit while its
handler is still running. Prefer explicit receive gating; exact pull/push/client
mechanism and any prefetch configuration await selection. No product claims newly
verified in this discussion.

Cost: less receive/claim pipelining, potentially a small gap between handlers; no
throughput target in brief requires such pipelining. At most one received unresolved
prompt per worker process, rather than an accumulated private waiting backlog.
Agreement: capacity gate and transport selection/reservation scope accepted.
Exact product/client receiving configuration remains for selection.


## P4 original agreement: priority when unresolved deliveries return

Status: historical agreement, now explicitly superseded by RabbitMQ selection's
returned-message priority exception; see current agreement below.

Existing QT2 requires higher-priority available prompts first; D5 restores abandoned
unresolved deliveries; P2 waives exceptional-path equal-priority FIFO only. P3
protects already reserved work from later arrivals. Once a reservation is abandoned
and its prompt returns to selectable work, the prompt is no longer protected as
that worker's already selected work.

Recommendation: retain QT2 across returned prompts: select highest submitted
priority among all currently selectable prompts, whether fresh or returned. No
redelivery boost. Example: priority-1 L returns while priority-3 H is selectable;
next selection must take H before L. Conversely returned priority-3 H must outrank
fresh priority-1 L. Return retains original base priority, not a fresh urgency.

Alternative: explicitly allow a transport's recovery lane to override priority.
This may simplify some candidate configurations, but is a real exception to QT2:
returned low-priority prompts could precede available high-priority prompts. The
exception would need concrete documented scope and verification; a finite bound
cannot be assumed. Do not call an exception bounded without evidence. Not
recommended before comparing complete strict-priority solutions; no native-only
requirement, and multiple queues are not automatically strict.

Cost of retaining QT2: candidates with incompatible native redelivery ordering need
additional selection mechanics or rejection; a simpler exceptional solution could
be revisited explicitly if all strict alternatives add disproportionate complexity.
No product behavior is newly asserted/verified here. Need official documentation
and meaningful runtime scenarios later, not documentation alone as proof.
Agreement: retain strict cross-priority selection for fresh and returned prompts,
with no redelivery boost or priority exception.


### Deferred prioritization controls

User requested recording a later enhancement, strictly after completing all
assignment scope: a configurable prioritization object with environment-supplied
defaults and admin-dashboard overrides, plus simulation and controls to guide/run
live application testing. Captured in the policy/UI backlog. No implementation,
runtime policy change, configuration architecture or extra infrastructure is
selected for current scope. Existing strict-priority rules remain authoritative.

## P5 agreement: outbox equal-priority tie-break

Status: explicitly agreed by the user; supersedes the earlier unaccepted outbox proposal.

Descending-priority outstanding-candidate selection is already agreed. Recommend
breaking equal-priority ties by oldest publication-intent creation time, then a
stable unique intent ID. Apply ordering before selecting the bounded batch. Exact
schema/SQL and batching values remain open. Retry/reconciliation creates a new
intent; do not sort by original job submission age or promise transport FIFO.

Alternative: arbitrary equal-priority selection requires less ordering but is less
reproducible to explain/debug; original-job-age selection gives old retries a place
ahead of other equal-priority intents and adds a policy not needed by the brief.
Cost of recommendation: one deterministic sort/tie-break (index choice remains
schema work), without claim/start/completion ordering or a fairness guarantee.
Agreement: priority DESC, intent creation time ASC, stable intent ID, applied before
bounded batch selection. Exact schema/indexes/SQL remain open.


## P4 revision: accepted RabbitMQ returned-message exception

User explicitly selected RabbitMQ and accepted native returned-message ordering
as an exception to strict base priority. Ordinary fresh queued prompts remain
priority ordered, but returned lower-priority prompts may precede higher-priority
available work. No bound on exception frequency/duration, no restoration mechanism
or application retry boost. Supersedes unconditional P4 above and any earlier
“no exception agreed” statements. P1/P2/P3/P5, DB authority, non-preemptive execution,
original priority and DB retry/backoff agreements stand. User's sub-percent/1%
expectation is unmeasured, not a guarantee or assumed limit. Topology/client/config
remain open. See [technology agreement](06-queue-technology.md#agreement-rabbitmq-with-returned-message-priority-exception).

## Spec 03 verification refinement — 2026-12-03

The user accepted D5 and the proposed real Broker/Store/process controls. Separate
checks verify full outbox priority/time/ID selection before LIMIT and fresh confirmed
RabbitMQ selection in order 3,2,1. A test-only TCP action gate holds low-priority A
while low B and high C are positively confirmed. Observed ready counts show both
remain selectable; releasing A causes C then B to reach their action gates, through
the production receive/claim/heartbeat/finalization path. This does not change the
accepted returned-message exception or assert global ordering over unpublished work
or concurrent starts/completions. No production priority framework/control is added.

# Dead-letter queue for poison messages

Status: policies/verification scope explicitly accepted on 2026-12-04, but the user
then explicitly deferred implementation to a new session. Current session is
specification-only; no DLQ source/tests/topology implemented. The consolidated
implementation specification is [gap-tasks/dlq.md](../gap-tasks/dlq.md). Earlier
proposals below are historical.

Source: the assignment PDF, page 7, lists "Dead letter queue for poison messages"
under Nice to Have. It does not define qualifying failures or delivery limits.

## Purpose and candidate cases

Retain messages that normal consumption cannot use outside the active queue, with
enough context to investigate and deliberately discard or redrive them later.
Quarantine does not repair a job or execute it.

Candidate cases, to be confirmed when designing this feature:

- Malformed messages, unusable job IDs, or unsupported message versions.
- Messages referencing jobs reliably confirmed absent from the authoritative DB.

A database outage is not proof of a poison message. Ordinary handler failures use
the job retry policy; exhausted FAILED jobs do not automatically enter the DLQ.
Our outbox publishes after job creation commits, so a legitimate message should
not arrive before its job is saved.

## Decisions to make when revisited

- Which failures go straight to quarantine, and which receive bounded redelivery
  (a finite number of delayed delivery checks) first? Choose limits and delays;
  message delivery counts are separate from job execution attempts.
- Use broker-native dead-letter support or a durable error store? Choose after
  queue technology, and define a reliable handoff before acknowledging the original
  delivery. Account for crashes and duplicate quarantine writes.
- What metadata and retention are needed? Candidates: original message, job ID
  when parseable, reason, timestamps, and delivery count. Avoid unnecessary payload
  exposure in logs or operator views.
- How can an operator inspect, discard, or redrive a message? Redrive must still
  obey current database eligibility and ownership; it cannot create a missing job
  or grant an extra execution budget.

## Verification when implemented

Verify that poison messages leave normal consumption, evidence survives a crash
during handoff, redelivery is bounded where configured, and redrive cannot bypass
job state or attempt limits. Confirm transient DB failures are not misclassified
and message retries do not consume execution attempts without a committed claim.

## Related discussion

[Missing-job decision and quarantine explanation](../design-questions/01-job-source-of-truth.md#follow-up-a-message-references-a-missing-job).
Baseline missing-job disposition is diagnostic logging plus acknowledgement after
authoritative confirmation. DLQ handling is an optional future enhancement.

Future-session handoff: [implementation task](../gap-tasks/dlq.md).
Task preparation does not accept the unresolved policies or test controls.

## Current classification proposal — awaiting agreement

User authorized implementation of this feature. After timeout policy agreement,
proposed immediate quarantine only for malformed job-ID prompts and PostgreSQL-
confirmed missing jobs. Ordinary failures (including execution timeouts) and
exhausted FAILED jobs remain in DB retry/history; dependency outages are not poison.
This replaces baseline log/ack for these two poison cases only if accepted. Durable
handoff, topology compatibility, metadata, storage bounds and operator controls
remain subsequent choices. No DLQ code/tests written.

## Classification agreement — 2026-12-04

User explicitly accepted immediate quarantine of malformed job-ID prompts and
PostgreSQL-confirmed missing jobs only. Ordinary action failures/timeouts/exhausted
FAILED jobs stay in DB retry/history. Dependency outages never prove poison.

## Handoff proposal — awaiting agreement

Recommend confirmed persistent mandatory republish to a separate durable quorum
queue `<work-queue>.dlq`, followed by acknowledgement of the original delivery.
Unconfirmed publication leaves the original recoverable; crash after confirmation
can duplicate the quarantine entry. Existing retained work-queue arguments remain
unchanged, avoiding a destructive redeclaration or native DLX migration. Native
dead-lettering is the alternative, with additional topology/policy management.
Metadata/storage bounds/operator controls remain subsequent decisions; no DLQ
implementation/tests before the material choices are accepted.

## Handoff agreement — 2026-12-04

User explicitly accepted confirmed republish: persistent mandatory publication to
durable quorum `<work-queue>.dlq`, positive routing/publisher confirmation before
acknowledging the original only. Unconfirmed publication preserves recovery of the
original; crash after confirmation can duplicate quarantine. Keep existing retained
work-queue declaration arguments unchanged; no native DLX migration/deletion.

## Storage proposal — awaiting agreement

Retain original bytes with allowlisted reason/source queue/quarantine UTC time/
worker ID/original priority, without copying arbitrary headers or normal-log raw
bytes. Proposed limits: 1,000 ready messages or 10 MiB body bytes, reject-publish,
no automatic TTL/eviction. Quorum limits may slightly overshoot in-flight; these
are operational limits, not strict disk quotas. Failed/oversized handoff leaves
the original recoverable and can delay work until operator space is freed. Fixed
limits avoid mutable queue-argument configuration for the first local version.
Inspection/discard scope and materially new verification controls remain to agree.
Reference: https://www.rabbitmq.com/docs/quorum-queues (length-limit semantics).

## Storage agreement — 2026-12-04

User explicitly accepted the storage proposal above: original bytes and allowlisted
reason/source/time/worker/priority, no arbitrary-header copying or normal-log raw
bytes; 1,000 ready messages or 10 MiB body bytes, reject-publish, no TTL/eviction.
Limits may slightly overshoot in-flight and do not bound all broker disk overhead.
Full/oversized handoff retains original and can delay work until operator action.

## Operator proposal — awaiting agreement

Recommend CLI-only bounded inspection (safe metadata, size/digest; explicit option
for raw bytes) and explicit discard-next-N. Inspection returns reserved messages
without ack and may change order; discard targets next entries at execution time,
not a previously inspected snapshot. No redrive/API/UI. Verification controls
remain to agree before tests; implementation waits for timeout verification.

## Operator agreement — 2026-12-04

User accepted bounded CLI inspection of safe metadata/size/digest, raw bytes only
with explicit opt-in, and explicit discard-next-N. Inspection returns reservations
without ack and may reorder them; discard acts on current next entries, not a
previous inspection snapshot. No redrive/API/UI.

## Verification proposal — awaiting agreement

Reuse real worker/HTTP/Store/RabbitMQ for classification, ordinary-job continuation,
DB-outage exclusion and capacity backpressure; CLI subprocesses for inspection/
discard and Compose restart for retention. One new control proposed: bounded test-
only transport subprocess gate using production Broker after confirmed quarantine
publish/before original ack; kill there to demonstrate recovery/duplicate handoff.
No production control switch or exhaustive fault claim. Await explicit acceptance
before writing these new tests. DLQ implementation waits for timeout gate completion.

## Verification agreement — 2026-12-04

User accepted all proposed real worker/HTTP/Store/RabbitMQ, CLI subprocess and
Compose restart checks, including the new bounded test-only transport subprocess
gate after confirmed quarantine publication/before original acknowledgement and
process death there. Gate uses the production Broker interface, adds no production
switch and proves transport handoff recovery/duplicates separately from the worker
classification journey. Existing DB fault and direct broker controls remain valid.
All material policies for this task are settled. Implementation is next after the
timeout full gate; no DLQ implementation or verification claimed yet.

## Implementation deferred to a new session — 2026-12-04

User explicitly instructed: do not implement DLQ now; prepare a clear specification
for a new session. This supersedes the earlier current-session implementation
request, without reopening accepted policies/seams. Consolidated requirements,
CLI guidance, compatibility, TDD sequence, evidence and limitations are in
[the specification](../gap-tasks/dlq.md). No DLQ runtime/tests/CLI/topology changes.

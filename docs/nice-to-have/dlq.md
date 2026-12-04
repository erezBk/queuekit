# Dead-letter queue for poison messages

Status: deferred until mandatory requirements are complete; implement only if time
allows. Recording this feature does not authorize implementation. Baseline confirmed-missing-job
handling was separately agreed as diagnostic logging plus acknowledgement.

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

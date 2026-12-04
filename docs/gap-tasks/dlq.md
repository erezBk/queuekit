# Implement a poison-message dead-letter queue

Missing optional assignment feature. Read ../nice-to-have/dlq.md and source-of-truth
message disposition rules. Current malformed and confirmed-missing-job prompts are
logged/acknowledged; failed jobs use DB retry/exhaustion, not a DLQ.

## First design question

Choose which confirmed poison cases to quarantine. Recommend starting with malformed
prompts and authoritatively confirmed missing jobs; this is not accepted. A transient
DB outage must not classify a message as poison. Normal job failures and exhausted
FAILED jobs remain outside the initial poison-message feature unless separately agreed.

## Remaining decisions

Select native dead-lettering versus confirmed republish, durable handoff/duplicate
semantics, finite delivery limits where needed, metadata/redaction and storage
bounds. Existing durable queue arguments cannot be silently changed in place:
plan compatible topology/migration for retained development queues. Decide minimal
inspection/discard behavior; redrive API/UI is not automatically in scope. This
message quarantine does not add persistent diagnostic Job Logs.

## Acceptance and evidence to agree

Poison messages leave active consumption and remain inspectable after restart;
crashes around handoff do not silently lose them under the chosen contract;
normal messages continue; transient DB errors do not quarantine valid jobs;
duplicates/redrive cannot bypass DB state or execution attempt budgets. Reuse real
RabbitMQ/Store/process seams, confirm new fault controls, show an isolated composed
journey, run full regressions and reconcile authoritative design/submission docs.

User requested a future-session handoff, not acceptance of these policy proposals.

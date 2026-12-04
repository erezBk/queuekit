# Persistent Job Log model

Status: not implemented; optional/recommended assignment data-model item. No
concrete storage/retention policy or implementation spec has been selected. This
record captures the 2026-12-04 coverage clarification, not implementation approval.

The assignment Data Model section (pages 4–5) describes associated job, log level,
message/metadata and timestamp. Its Should Have list separately requests structured
JSON logging with job context, without specifying a storage destination or expressly
linking that bullet to this model.

Current JSON logs go through Python LogRecord → JsonFormatter → StreamHandler to
stderr. There is no JobLog model/table, DB log handler or application log query API.
Durable job_attempts are attempt history, not general logs. Docker-collected process
output does not provide an application-owned job log store.

Before implementing, decide which job events belong in durable logs, required
fields and redaction, storage location, retention/volume limits, retrieval needs,
and how log-write failures interact with job transactions. A retrieval endpoint
is optional design scope, not explicitly required by the brief. Confirm behavioral
test seams before implementation. Preserve existing lifecycle/ownership authority.

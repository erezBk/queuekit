# Job Log model

## Job Log model — structured output only

Agreed 2026-12-04: use a structured Job Log model for logging, emitted through the
existing JSON process output. Do not plan or implement application-owned log
persistence: no job_logs table, database logging handler, storage pipeline,
retention system or persisted-log retrieval API. This supersedes the earlier
PostgreSQL storage proposal and all pending persistence planning.

Logging remains best-effort diagnostic output; failures must not roll back job
transitions, change business outcomes or cause action replay. Jobs and
job_attempts remain authoritative. Docker/runtime collection of stderr remains
external to the application. The accepted JobLog model is implemented for
job-associated output, with UUID job_id, info/warning/error level, message, safe metadata and UTC timestamp.
Existing event/severity and top-level context are retained for compatibility.
Messages use stable event names. Non-job operational records keep their format.

Active topic: [Job Log model](../design-questions/11-job-logs.md).

Assignment: optional/recommended Job Log shape contains associated job, level,
message/metadata and timestamp. The brief does not explicitly require persistence.
The dedicated model now formalizes these categories in existing JSON output.
This record no longer tracks a persistent-storage enhancement.

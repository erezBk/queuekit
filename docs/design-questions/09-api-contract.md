# Agreed API contract

Status: user explicitly accepted the complete proposal. All contracts below are
agreed; remaining implementation details are listed at the end. User requested
all six operations together. Design acceptance does not authorize implementation.

## Conventions and routes

JSON, UUID IDs, lowercase enums, timezone-aware timestamps returned as UTC RFC3339.
Reject extra request fields, invalid values/types and malformed input with 422;
no implicit string-to-number coercion. Nullable response fields appear as null.
Hide ownership tokens, leases and outbox internals. These HTTP contracts preserve
the existing lifecycle, retry-cycle and health agreements.

| Operation | Route | Success |
| --- | --- | --- |
| Submit | POST /jobs | 201 Job, Location: /jobs/{id}; 200 current Job for matching key |
| Retrieve | GET /jobs/{id} | 200 Job |
| List | GET /jobs | 200 JobPage |
| Cancel | POST /jobs/{id}/cancel | 200 Job |
| Retry | POST /jobs/{id}/retry | 200 Job |
| Health | GET /health | 200 healthy/degraded; 503 unavailable |
| Agreed liveness | GET /health/live | 200 {"status":"alive"} |
| Dashboard health stream | GET /health/stream | 200 text/event-stream, named health events |
| Dashboard workload burst | POST /workloads | 201 receipt; 200 same-input replay |

The dashboard extensions were directly authorized on 2026-12-04. Their concrete
contracts and trade-offs are recorded in [the client topic](10-client-app.md#implementation-authorization--2026-12-04)
and [README](../../README.md#admin-dashboard). SSE carries the exact Health JSON
model, including unavailable observations, in event data. Workloads require a
UUID request_id, strict per-type counts totaling 1–100 and optional priority 1–3;
success returns request_id/total/job_ids/replayed. Receipt/jobs/outbox are atomic,
same normalized input replays IDs, and changed input under the same UUID is 409.
Existing single-job and health HTTP behavior remains as below.

201 describes an already durably created resource, though execution is asynchronous;
202 is an alternative. Command routes avoid arbitrary status PATCHes. Responses are
snapshots; workers may advance a job before the response reaches the client.

## Submission

Body: type required enum email/webhook/report/batch; payload required matching object;
priority integer 1–3 default 1; scheduled_at nullable aware timestamp default null.
Future schedule => scheduled; omitted/null or time <= submission DB time => pending.
No client max_attempts. Optional Idempotency-Key header: 1–255 ASCII letters/digits/
hyphen/underscore/period, case sensitive, no trimming. Absence means independent work.

Compare original validated type, payload, defaulted priority and requested
schedule. Normalize schedule to UTC microseconds (reject finer precision), omitted/
null equivalent; preserve explicit past times as original inputs. Object key order
irrelevant, array order significant, strings exact, JSON numbers compare by value,
booleans distinct from numbers. Validate before lookup. Matching retained key =>200
current existing Job; differing input =>409 idempotency_conflict, no mutation/new work.
The full comparison scope and normalization above are agreed.
Do not compare mutable available_at as original schedule. Agreed storage: immutable
nullable jobs.requested_scheduled_at TIMESTAMPTZ alongside existing immutable
type/payload/priority. Omitted/null schedule stores SQL NULL; explicit past timestamps
remain stored for immediate jobs. No snapshot/hash needed; atomic SQL protocol open.

Retain key bindings for job lifetime, no cleanup/reuse initially, satisfying
>=24h. Atomic unique-key arbitration and job/outbox transaction must prevent duplicate
creation; exact concurrent SQL protocol remains open. Uncertain commit =>503 with
possible-commit and same-key retry guidance; absent key cannot promise deduplication.

### Mock payloads and successful results

| Type | Payload | Result |
| --- | --- | --- |
| email | {"to":"user@example.com","subject":"Hello","body":"Welcome"} | {"message_id":"mock-email-123"} |
| webhook | {"url":"https://example.com/hook","data":{"event":"created"}} | {"status_code":200} |
| report | {"report_type":"sales","parameters":{"month":"2026-12"}} | {"file_url":"https://example.com/mock-reports/123"} |
| batch | {"items":[{"id":"a"},{"id":"b"}]} | {"total_items":2,"processed_items":2} |

All illustrated fields required. to: Pydantic EmailStr; subject and report_type:
nonempty strings; body: string, empty allowed. url: Pydantic HttpUrl, including its
built-in HTTP(S) syntax and 2083-character maximum.
data/parameters: JSON objects. report_type is a mock label, no real report engine.
items: JSON array of 1–10 arbitrary JSON values, with no item schema or content
validation. Objects, strings, numbers, booleans, null and nested arrays are accepted;
stable position supports checkpointing. Return 422 for empty or >10-item batches.
All actions remain mocked. This supersedes the original object-only item rule.
General request-body limits and other string ceilings remain unselected.

## Shared Job response

```json
{
  "id":"b8be3a18-cf64-45ce-987c-f38ee01bdc31",
  "type":"batch",
  "payload":{"items":[{"id":"a"},{"id":"b"}]},
  "status":"pending",
  "priority":1,
  "attempts":0,
  "max_attempts":3,
  "retry_cycle":1,
  "progress":{"completed_items":0,"total_items":2,"percent":0},
  "result":null,
  "error":null,
  "available_at":"2026-12-03T12:00:00Z",
  "created_at":"2026-12-03T12:00:00Z",
  "started_at":null,
  "finished_at":null
}
```

status: scheduled/pending/processing/completed/failed/cancelled. attempts counts
current-cycle committed claims. result: matching type-specific object after success,
otherwise null. error: null or {"code":"simulated_failure","message":"Mock webhook
failed."}; lease expiry can use lease_expired. Safe messages, no traces. Existing
error policy: retain through automatic waiting, clear on claim/manual retry.
progress null for non-batch, otherwise checkpoint-derived object; percent rounded
to two decimals. 100% checkpoint does not imply completed status. Automatic retry
preserves checkpoint, manual retry resets it. started_at is current cycle's first
claim; finished_at terminal transition. available_at is current eligibility, not
immutable original schedule. updated_at is omitted from every Job response; see the
review resolution below. No last-modification timestamp is exposed.

## Retrieval and listing

GET /jobs/{id}:200 Job, 404 job_not_found, 422 malformed UUID. No separate result/
error routes needed. GET /jobs accepts optional single status and type combined
with AND; limit integer 1–100 default20, offset integer>=0 default0. Fixed sort
created_at DESC,id DESC. JobPage={"items":[Job],"limit":20,"offset":0,
"next_offset":null}. Fetch one extra row to return next_offset=offset+limit if
more exist. No total query. Full Job list rows favor consistency over smaller
summaries. Offset pages can skip/repeat as data changes; cursor pagination is a
future alternative, not a frozen snapshot of mutable status membership. Query/index
plans remain to be validated; no extra index implicitly approved.

## Cancellation and retry

POST /jobs/{id}/cancel, no body: atomic pending/scheduled=>cancelled, set finished_at;
return200 Job. Already cancelled=>200 current Job; other known statuses=>409
job_not_cancellable. Missing=>404. Conditional transition races safely with claiming;
no queue purge or interruption of processing jobs. Scheduled automatic retries can
also be cancelled.

POST /jobs/{id}/retry body {"expected_retry_cycle":1}, integer>=1 required:
existing atomic FAILED+matching-cycle precondition, cycle increment, stored budget
preserved, attempts0, immediately pending with outbox intent; clear result/error/
started_at/finished_at and reset batch checkpoint. Return200 Job snapshot. Missing
=>404; stale/ineligible=>409 retry_conflict with current status/cycle. Unlike cancel,
no replay of prior successful retry; delayed repeats cannot grant another cycle.

## HTTP error envelope

```json
{"error":{"code":"retry_conflict","message":"Job is no longer failed in the requested retry cycle.","details":{"current_status":"processing","current_retry_cycle":2}}}
```

HTTP error envelope differs from Job.error execution outcome. 422 validation_error:
details.issues=[{"path":"payload.to","message":"Expected a valid email address."}].
404 job_not_found; 409 conflicts above; 503 service_unavailable on unavailable or
unconfirmed persistence; 500 internal_error for unexpected faults, safe message.
Submission 503 explicitly explains possible commit and retry with same key. Broker
outage alone does not reject a successfully persisted job/outbox.

## Health

```json
{
  "status":"healthy",
  "checked_at":"2026-12-03T12:00:00Z",
  "reasons":[],
  "dependencies":{"database":{"status":"up","reason":null},"broker":{"status":"up","reason":null}},
  "workers":{"fresh":{"idle":1,"busy":2,"draining":0},"reason":null},
  "jobs":{"counts":{"scheduled":0,"pending":4,"processing":2,"completed":10,"failed":1,"cancelled":0},"reason":null},
  "queue":{"ready_messages":4,"reason":null},
  "outbox":{"outstanding_intents":0,"reason":null}
}
```

Dependencies up/down/unknown. Missing fresh/counts/ready_messages/outstanding_intents
=>null with reason, never invented zero. Existing policy: required DB/broker down/
unknown=>503 unavailable; otherwise no fresh idle/busy workers or missing stats=>200
degraded; else200 healthy. Fresh age<30s, busy-only capacity healthy. Queue counts
selectable copies including duplicates, excluding reservations; outbox counts intent
rows, jobs logical jobs. Independent bounded read-only observations, no atomic global
snapshot or maintenance progress guarantee. Diagnostic 503 keeps this health schema,
not the HTTP error envelope.

## Agreement and remaining work

User accepted the complete proposal: 201 creation, shared full Job responses,
offset pagination, full original-submission comparison/normalization, lifetime key
bindings, nonempty batch inputs, repeated-cancel success and guarded retry, plus
the error and health schemas above. Alternatives remain documented as rationale,
not pending choices.

Still open: general request-body/other string limits, atomic SQL/concurrent-key
protocol, database clock
semantics, query/index plans and bounded health probe mechanics. No fingerprint
column, new index, implementation or exact test seam is authorized by acceptance.

## Validation refinement: Pydantic and mock batch scope

User directed email/webhook validation to Pydantic and limited batches to ten items
without checking item contents. Keep existing minimum one item; the prior object-only
item restriction is superseded. At the JSON API boundary any JSON value is acceptable
as an item. No item IDs, required properties, business rules or nested item models.
The batch handler treats items as opaque mock work units and advances by array position.

Use EmailStr (with its email-validator dependency) and HttpUrl; use Pydantic's native
format/length errors and list min_length=1/max_length=10. Translate error location/message
into the agreed 422 error.details.issues envelope; do not duplicate email/URL checks
with handwritten regexes or replace this envelope with framework defaults. Exact
library message wording is not a fixed API promise. Validation means syntax/constraints,
not mailbox deliverability or URL reachability. No real outbound calls added.

Comparison uses validated submission data, including standard Pydantic normalization;
exact-string equality refers to those validated values. No additional normalization
policy selected. Body-size limits remain distinct from the number of batch items.

Documentation checked: Pydantic networks and errors documentation (EmailStr, HttpUrl,
url_too_long, structured errors, bounded lists). Defaults verified for design guidance;
exact compatible release still verified/pinned at setup. No application implementation.

## Review follow-up: updated_at conflicts with the accepted schema

Status: resolved by explicit user decision: remove updated_at from API responses.
The earlier accepted Shared Job example included updated_at, but schema S11
selected no updated_at column. The discussion below records the conflict and
alternatives considered; the resolution at the end governs the current contract.

Existing timestamps describe creation, current-cycle first claim, terminal outcome,
eligibility and attempt outcomes. None records every current-job change: automatic
claims, retry scheduling and batch checkpoints are examples. Returning request time
would describe observation, not mutation; taking the maximum existing timestamp
does not reconstruct a general last-modification time.

Alternatives:

- Remove updated_at from the public contract and keep the accepted schema. Smallest
  solution when there is no last-change consumer; clients still receive current
  state/progress but have no single last-modification timestamp.
- Persist last physical jobs-row modification time, including lease renewals. Easy
  broad meaning but heartbeat traffic changes it even without execution progress.
  It cannot imply useful work, handler health or whole-system activity.
- Persist last public job-data change time, covering creation, lifecycle changes,
  current-cycle resets and checkpoint advances, excluding lease-only heartbeats,
  reads, matching idempotent submissions and no-op commands. More useful for UI
  freshness, but requires maintaining an explicit mutation policy across writers.
  Related-table-only changes (workers/outbox) do not change public job data.

If retained, define initialization, the event set, DB time source and transactional
update rules; rejected/stale/rolled-back writes must not advance it. A trigger versus
explicit SQL is a later implementation choice. Do not call it exact commit time
without such a guarantee. Timestamp precision/clock adjustment mean it is not a
unique monotonically increasing revision, optimistic lock, event history, lease
signal, or current-PENDING episode/cooldown field.

Recommendation presented: omit it initially unless a concrete last-change use case
is desired; if desired, prefer explicit public-data-change semantics over treating
lease heartbeats as progress.

Agreement: user explicitly chose removal from the API. Omit updated_at from the
shared Job response used by submission, retrieval, listing, cancellation and retry.
Do not replace it with null, response time or a derived timestamp. Keep the accepted
schema without an updated_at column. Existing lifecycle timestamps remain as agreed.
This resolves the review conflict; no application implementation is authorized.


## Spec 01 D1: temporary supported submissions proposal

Status: accepted on 2026-12-03 with all spec 01 recommendations. Implementation authorized.

Support immediate email only in spec 01. Validate the complete final-contract
request (including type-specific payload) and Idempotency-Key before lookup.
Malformed input retains 422 validation_error. A valid non-email type returns 422
unsupported_job_type in the existing HTTP error envelope, before persistence.
For email, arbitrate an existing key first: matching original input returns 200,
different input returns 409, regardless of current scheduling eligibility.
For new work, compare scheduled_at with DB time inside submission: a future
schedule returns 422 unsupported_schedule with no job, key binding or intent.
Omitted/null/past schedules are supported; preserve explicit original timestamps.
No broker dependency is introduced for submission.

This avoids accepting work without its handler/scheduler. Using dedicated codes
lets callers distinguish a temporary release limitation from malformed input.
Alternative: implement scheduler and all handlers now, expanding beyond spec 01;
accepting unsupported work without them could strand jobs. These temporary errors
must be removed as later milestones add support; the final API contract stands.

Next discussion after agreement: D2 database serialization/clock protocol, followed
by the remaining affected decisions and explicit behavioral-seam confirmation.


### Spec 01 validation/storage implementation

D1 was accepted with all spec 01 recommendations. HTTP/persistence/transport
verification seams are accepted. Validation occurs before key lookup. JSON strings
must be valid Unicode without NUL because PostgreSQL JSONB cannot represent those
values; reject them with 422 validation_error rather than reporting DB unavailability.
Nonfinite JSON numbers are invalid. No new body/string size ceiling is imposed.
The final API still includes later job types/routes; their temporary rejection is
specific to this incomplete release. See spec 01 for implementation evidence.

## Spec 02 supported scope and retry errors

Explicit implementation request and approval of spec 02 D1–D6/verification controls
supersede spec 01's temporary future-schedule and webhook rejection. Email/webhook
now accept immediate/future schedules. Report/batch stay unsupported until spec 05.
POST /jobs/{id}/retry accepts only strict expected_retry_cycle >=1; acknowledged
commit returns 200 full Job. Missing jobs return 404; stale/ineligible 409 includes
current_status/current_retry_cycle; malformed UUID/body returns 422. Broker outage
does not reject durable retry. DB-unavailable/unconfirmed POST retry returns 503
with possible-commit guidance: GET current Job and retain the original expected
cycle if resending. This intentionally neither replays old success nor silently
refreshes the precondition. Scheduling/retry never change original key comparison.

## Spec 03 accepted implementation refinements — 2026-12-03

The user confirmed all D1–D5 recommendations and verification controls and requested
implementation. GET /jobs now rejects unknown and repeated query keys, validates
ASCII decimal integer text, and accepts all final status/type filters. The Store
owns a single filtered created_at DESC/id DESC limit+1 query. Full Job serialization
is shared with retrieval; no total/updated_at/ownership fields are added.

POST cancel rejects any nonempty body, including {} and null, with the existing
422 issues envelope. Under the job lock it preserves error, started_at, available_at,
checkpoint and immutable/current-cycle fields, setting only status/finished_at and
ensuring cleared ownership. Already cancelled is unchanged. Commit failure/uncertainty
returns 503 with cancellation-specific possible-commit/GET/safe-resend guidance.
No command receipt or request-internal reconciliation is added. Existing broker
outages do not prevent a DB-acknowledged cancellation. See spec 03 for evidence.

## Spec 05 implementation supersedes temporary type restrictions

The user requested spec 05 implementation and separately confirmed expanded real
verification seams on 2026-12-03. All four types now accept immediate/future schedules.
Report returns only a mock file_url with null progress. Batch returns the agreed
checkpoint-derived progress and full summary after conditional completion. Earlier
unsupported report/batch release notes are historical. No new HTTP endpoint or model.

## Spec 06 operational resolution — 2026-12-03

D1–D6 and expanded real-service diagnostic seams were explicitly approved. The
Health model above is exact: only fresh idle/busy/draining counts, no extra total.
Top-level reasons, in stable order: database_unavailable, broker_unavailable,
workers_unavailable (or no_active_workers), job_counts_unavailable,
queue_depth_unavailable, outbox_count_unavailable, omitting reasons that do not apply.
Section/dependency reasons are probe_timeout (deadline or SQL/lock timeout),
probe_failed (confirmed failure), queue_missing (successful broker connection but
passive destination absent), database_unavailable (dependent stats cannot run), or
probe_cleanup (previous child is still being reaped). Success has null reason.
Confirmed connectivity failure is down; timeout/indeterminate connectivity is unknown.

Collection is shared per API process, never historically cached. Five-second parent
deadline retains finished sections; unfinished values remain null/unknown. A transient
probe child isolates driver cancellation: terminate/reap it and its sockets, keeping
the slot occupied until cleanup; new callers during cleanup return unknown promptly.
Read-only DB probes use 2s connect/1s statement/lock limits; broker uses a 2s envelope,
1s passive inspection and 1s close allowance under the parent deadline. Tests use
six-second HTTP/two-second socket-close tolerances for scheduling. These are finite
local checks rather than a production latency guarantee. Worker staleness and report
interval are QUEUEKIT_PRESENCE_STALE_SECONDS=30 and QUEUEKIT_PRESENCE_INTERVAL=10,
validated positive/finite with report interval strictly below staleness.

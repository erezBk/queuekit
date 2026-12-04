# Client app: requirements and scope

Status: dashboard direction and burst workload scope agreed on 2026-12-04.
Technology, detailed contracts and implementation plan remain unagreed.

## What the assignment requires

The assignment PDF's system overview (page 2) depicts a client calling the API,
but does not require delivering a separate client app. Its API requirements
(pages 2–3) are submission, status/result/error retrieval, filtered listing by
status/type, pending/scheduled cancellation, failed-job retry, and health with
queue statistics. Pages 3–5 define four mock job types, priority, attempts,
progress, scheduling, results, timestamps and idempotency.

No frontend framework, screen design, authentication, live-update mechanism,
client packaging, or client-specific acceptance tests are prescribed. The
submission requires an example request in README (page 7), not a graphical UI.
Client submissions are jobs over HTTP; sending email/webhooks remains mocked.

## User direction — 2026-12-04

User selected an admin dashboard centered on a system-design-style visualization:
API, queue, database and workers with the statistics available from health.
The health response should also be served through a new SSE endpoint. Jobs use
separate polling every few seconds with a dropdown to choose the interval.
A button opens new-job submission. This authorizes a mockup now, not backend
SSE implementation or a selected frontend stack.

User additionally requires a Cancel button on every pending or scheduled job.
The mockup exposes it for both states and changes the demo row to cancelled.
This matches the existing backend cancellation eligibility. During real
integration, a job may start after polling; handle the API conflict and refresh
the row rather than assuming cancellation succeeded.

User refinement: cancelled badges use a warm red/orange treatment similar to
failed, distinct from processing. New-job submission and Inspect open modal
dialogs rather than inline boxes. Mockup uses native dialogs with Close buttons,
Escape dismissal, and modal focus handling.

Mockup: `output/queuekit-dashboard.html`, using illustrative data and local
interactions. Health shows aggregate idle/busy/draining worker counts; current
health does not expose individual identities or per-worker job assignments.
Database statistics are job counts and dependency status, not database performance.
Queue ready depth counts delivery copies, not unique logical jobs.

## Discussion awaiting input

### Mixed workload generator — proposal under discussion

User proposed a second form alongside single-job submission: specify counts per
job type (for example 10 email + 20 report), then send one request to a server
endpoint that generates and submits those jobs. Purpose: make assignment review
and system behavior easier to explore. Discussion only; implementation and exact
contract are not agreed.

Recommendation presented: begin with a bounded burst of ordinary mock jobs.
Generate payloads server-side but reuse normal validation/submission and the
durable job/outbox flow, rather than publishing straight to the broker. This
exercises persistence, publication and workers; one generator request does not
measure concurrent HTTP submission capacity. A controlled sustained arrival rate
would be a separate, more involved generator lifecycle.

Agreement: user accepted the burst direction and requested an explanation inside
the UI. The mockup adds Single job / Test workload modes in the submission modal,
editable per-type counts, a computed total and a preview-only send interaction.
UI copy explains server-generated samples through normal submission, a one-time
burst, observing the backlog and workers, and mocked actions. No continuous-rate
generator or HTTP benchmark is implied. Backend implementation is not authorized.

Awaiting input: review the workload form and explanation.
Later questions: limits, priority mix, run grouping/visibility, duplicate-click
and uncertain-request handling, partial acceptance, generation lifetime and
response semantics. No run storage, endpoint name or numerical limit chosen.

Review the dashboard layout and interaction direction. The SSE route name,
publication cadence, shared collection, reconnect/staleness behavior and stream
failure representation remain unagreed. Detailed submission fields and job
controls also need planning; mockup choices are not accepted API changes.

Consult [the existing UI ideas](../ui-ideas.md) during frontend planning.
Policy configuration/simulations remain deferred ideas, not required client work.
The existing [API contract](09-api-contract.md) supplies exact request/response
behavior; a new client does not implicitly change backend policy.

# Client app: requirements and scope

Status: implementation directly authorized on 2026-12-04; the implementation
record below supersedes historical mockup-only restrictions.

## Implementation authorization — 2026-12-04

User directly requested Vite + TypeScript + Vue 3 + Tailwind implementation and
server integration, then resumed work on `impl/client-app`. This supersedes the
mockup-only restrictions below. User separately confirmed real HTTP SSE/workload
tests and browser submit/inspect/cancel/polling tests. No application work was
performed during the interrupted request before branch switching.

Implementation choices within that request:

- Vue Composition API, typed HTTP client, independent jobs/health composables and
  presentational canvas/dialog/status components. No router or global state
  library is needed for this single dashboard. Tailwind uses its Vite plugin.
- Optional Compose client profile, production Nginx build and same-origin `/api`
  proxy; Vite uses the same prefix during development. No permissive CORS added.
- `GET /health/stream` emits named `health` events containing the existing schema,
  including unavailable observations. One loop per API process collects only
  with subscribers and waits 2s after each bounded collection. One-slot subscriber
  queues discard superseded observations; new connections await a fresh snapshot.
  SSE advertises 3s reconnect delay; the UI marks a disconnected or >12s-old
  stream stale. No persistent event history or worker identity API is added.
- Jobs poll at selectable 2/5/10/30s or pause, after completion of the previous
  request. Filters/pagination abort superseded reads. Existing job commands are
  reused, with race/error feedback and original retry-cycle retention on uncertainty.
- Burst counts total 1–100, one priority for the mix. `POST /workloads` uses a
  UUID request_id. A fifth table, workloads, stores a normalized manifest and
  generated job IDs. Receipt, ordinary jobs and outbox intents share one bounded
  transaction; concurrent identical requests converge, differing input gets 409.
  Replays return stored IDs. No partial acceptance or background generator exists.
  This replaces the earlier tentative per-job-key approach: atomic acceptance
  makes ambiguous responses easier to explain at the cost of one retained receipt
  table and a small burst cap. Same internal submission operation is reused.
- UI copy explains the burst. Unknown counts remain unknown; aggregate worker
  presence and job counts never imply individual assignments or DB performance.
  Modal drafts retain an uncertain request identity while the page stays open;
  full browser reload loses it, which README calls out.

## Verification evidence — 2026-12-04

Subsequent UI refinement: user requested dark mode as the default with a theme
toggle. Shared semantic color tokens now cover both palettes, including status
badges, canvas, alerts, controls and modals. A header sun/moon button saves the
choice in localStorage; a blocking initialization script applies it before Vue
renders. If storage is unavailable, switching works for the current page and
fresh visits default dark. Browser checks verified fresh dark, both toggles and
saved theme reloads without browser errors; dark dashboard/modal screenshots were
inspected. This change does not add or seed any jobs.

- `python scripts/check-spec06.py` exited 0 in isolated project
  `queuekit-spec06-63015e55e1d3`: 128 tests passed in 321.39s, Ruff lint/format,
  query plans, composed submission/outage/scheduling/cancellation/recovery/batch
  journeys, worker presence/logs, retained-volume restart, migration failure
  gating and independently confirmed cleanup. The new HTTP workload and SSE
  tests were each observed failing with 404 before their routes were implemented.
- `npm run build` passed (Vue/TypeScript checking plus Vite production bundle),
  `npm run check:format` passed, and `docker compose build client` passed with
  pinned Node/Nginx digests and `npm ci`.
- `DASHBOARD_URL=http://127.0.0.1:5180 npm run test:e2e` passed both Chromium
  journeys in 7.7s through production Nginx: live SSE, single scheduled submission,
  inspect/Escape dismissal, cancellation/status update, polling interval, mixed
  burst submission, and 375px-width overflow check. Desktop and mobile screenshots
  were rendered and inspected locally under ignored `output/playwright/`.
- The responsive check initially failed with document width 623 at viewport 375;
  containing absolute screen-reader labels inside the scrolling jobs panel fixed
  that exact failure. A formatting-induced multi-statement Vue handler parse
  failure was corrected by moving the statements into a named handler; final
  type/build/container/browser checks passed afterward.

Finite coverage: no production load benchmark, exhaustive browser matrix,
dedicated workload fault injection or proof of every concurrent failure schedule.
The real HTTP tests cover normal creation/replay/conflict/validation and repeated
SSE observations; existing submission transaction tests/regressions also passed.
The UI retains uncertain submission identity only while the page remains open;
there is no persisted browser draft, run history/filter, or receipt cleanup policy.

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

## Earlier design discussion (superseded by implementation record above)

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

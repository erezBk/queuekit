# UI ideas backlog

Capture UI ideas here as they arise. Revisit this document when frontend planning
starts. Ideas are not accepted implementation scope; requirements, backend policy
agreements, and delivery priorities remain in the design documents and assignment
plan. Frontend implementation was subsequently directly authorized on 2026-12-04;
see [client implementation record](design-questions/10-client-app.md). Deferred
policy/simulation ideas below remain distinct from that dashboard scope.

## Scheduling policy explorer

User proposed an impressive UI for configurable, use-case-dependent retry priority.

- Offer understandable policies: original priority/no retry boost; retry-first
  within the same base priority; retries before fresh work.
- Show a sample backlog and preview how changing policy changes selection order.
- Explain who benefits and who waits longer under each policy.
- Present backoff separately from selection priority so eligibility and urgency
  are not confused.
- Distinguish an illustrative preview from controls that actually change running
  system configuration; interactive preview alone need not alter backend policy.

Current agreed backend behavior: original priority, no retry boost. Runtime policy
configuration is a future enhancement. Before adding live controls define shared
publication/dequeue behavior, validation, persistence and effects on already queued
messages. Aging remains deferred and is not implicitly added to scope.

References: [priority discussion](design-questions/05-priority.md),
[configurable policy enhancement](nice-to-have/scheduling-policy-ui.md).

## Future additions

Mixed workload form proposed by user: enter quantities per job type and submit
one server-generated workload while observing the dashboard. Burst versus
sustained load and the endpoint contract remain under discussion in the
[client topic](design-questions/10-client-app.md#mixed-workload-generator--proposal-under-discussion).
This proposal does not authorize implementation or bypass normal job submission.

2026-12-04: user requested an admin-dashboard mockup with a central system canvas,
health statistics delivered via SSE, job listing polled at a dropdown-selected
interval, and new-job submission. See [client discussion](design-questions/10-client-app.md).
This is the requested design direction; runtime SSE and frontend implementation
remain to be planned. Existing health supports aggregate worker modes only.

Append concrete UI ideas here with their context, user value, status, and backend
dependencies. Do not silently turn suggestions into agreed frontend scope.


## Later enhancement: configurable policy and admin testing

Explicit user sequencing: only after accomplishing everything in the assignment,
if time remains. Desired direction: prioritization configuration object taking a
default from environment settings, with admin-dashboard configuration, simulations
and controls to guide/run live application testing. Simulation should be clearly
distinguished from actions against the running application. This records a future
idea, not current implementation authorization or a selected configuration design.
Shared publication/dequeue semantics, effects on queued work and test-control
behavior remain to be designed then. Current strict-priority policy stays unchanged.

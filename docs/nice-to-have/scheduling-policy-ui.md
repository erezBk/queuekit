# Configurable scheduling policy and UI

User expressed interest in configurable retry ordering with an explanatory UI.
Candidate future enhancement; no UI implementation, configuration mechanism,
runtime configuration or extra delivery scope has been authorized/agreed. The
initial backend policy is now agreed: original priority with no retry boost.
UI ideas are centralized in [UI backlog](../ui-ideas.md).

Possible initial controls: no retry boost, retry-first within equal base priority,
or retries before all fresh jobs. Show a small example backlog and resulting
selection order so the urgency/fairness trade-off is visible. Keep retry backoff
separate from selection priority. Aging remains explicitly deferred, not implicitly
promoted into scope by this idea.

Implementation would need one shared policy applied consistently to publication
and dequeue, validation, persisted configuration/version semantics, and a decision
on whether changes affect already queued work or only future publication. A UI
switch alone cannot reorder existing messages. No architecture or semantics for
runtime reconfiguration selected. Implement only after mandatory scope and if time
allows, with explicit scope agreement.


## Later enhancement: configurable policy and admin testing

Explicit user sequencing: only after accomplishing everything in the assignment,
if time remains. Desired direction: prioritization configuration object taking a
default from environment settings, with admin-dashboard configuration, simulations
and controls to guide/run live application testing. Simulation should be clearly
distinguished from actions against the running application. This records a future
idea, not current implementation authorization or a selected configuration design.
Shared publication/dequeue semantics, effects on queued work and test-control
behavior remain to be designed then. Current strict-priority policy stays unchanged.

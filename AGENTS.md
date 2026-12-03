# Project Instructions

Work carefully, don’t rush changes. Always search for the cleanest and best solution.
Evaluate different solutions instead of picking the first that comes to mind.
Ensure a clean architecture and codebase, don’t shy away from big refactors – embrace
them, if they make sense.

## Resume design discussions

Before continuing design discussions, read the "Resume here" section in
[docs/assignment-plan.md](docs/assignment-plan.md), then its linked current topic,
[docs/system-design.md](docs/system-design.md), and the relevant entries in
[docs/open-design-questions.md](docs/open-design-questions.md).

The resume section is the source of truth for where to continue, not proof that a
proposal is agreed. The system design consolidates agreed behavior; question
documents retain explanations, alternatives, and follow-ups. The open-question
register is a backlog, not a competing ordered agenda. DECISIONS.md is the concise
submission summary. Surface contradictions rather than inventing a resolution.

Explain one design question at a time, including reasons and meaningful trade-offs.
Keep follow-ups in the same topic document. Respect the user's learning pace;
continuing design discussion does not authorize application implementation.

After each design-discussion turn, update "Resume here", even if the turn only
explained a proposal and no agreement was reached. Record the exact question or
proposal awaiting input; never infer agreement from silence. After an agreement,
synchronize the affected topic, system design, decision summary, and open-question
entries as appropriate, checking for conflicting rules. Keep the resume pointer
short and distinguish the next planned discussion from proposals already presented.
A new user instruction can redirect the recorded order.

## Local interview preparation

For future interview-worthy design decisions, create or update a dedicated note in
`interview-prep/` covering the question, chosen approach, reasons, alternatives,
pros/cons, limitations, and likely follow-up questions. Keep this folder ignored by
Git. These local learning notes supplement the authoritative design documents;
they do not replace them or imply agreement on an unaccepted proposal.

## UI ideas backlog

Capture UI ideas encountered during discussion in `docs/ui-ideas.md`. Consult that
backlog when frontend planning begins. Keep ideas distinct from agreed scope and
backend decisions; a UI idea does not authorize implementation or runtime policy
changes.

# Assignment gap handoffs

Requested 2026-12-04: write tasks for separate implementation sessions; do not
implement them in this planning session or create new chats automatically.

Read AGENTS.md, assignment-plan.md Resume here, system-design.md and the relevant
open-question/topic entries first. Keep completed JobLog output intact: no log
persistence is planned or permitted. Preserve the user's existing changes.

| Task | Status | Suggested order |
| --- | --- | --- |
| [Two-worker demonstration](two-workers.md) | Existing capability; verification task prepared | First |
| [Job runtime timeouts](job-timeouts.md) | Missing optional feature; policy unresolved | Second |
| [Poison-message DLQ](dlq.md) | Missing optional feature; policy unresolved | Third |
| [Queue-load autoscaling](autoscaling.md) | Optional proposal outside assignment lists; not accepted | Separate scope decision |

The order is a recommendation, not an agreement. These are handoffs, not completed
implementation specs. The user has not accepted timeout/DLQ/autoscaling policies.
Reuse previously approved HTTP/real-service/process-output/Store seams where
applicable; confirm additions and materially changed controls before writing tests.
No new tests or application changes were made to prepare these tasks.

Baseline: JobLog full isolated spec06 gate exit 0, 128 tests in 310.03s plus Ruff,
query plans, composed journeys/restart and independent cleanup. This evidence
predates these tasks and does not verify the new work. Implementation sessions
must record their actual changed-source checks and update coverage/decisions.

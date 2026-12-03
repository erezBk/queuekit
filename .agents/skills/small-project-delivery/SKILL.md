---
name: small-project-delivery
description: Implement, integrate, and review a short end-to-end assignment against its acceptance criteria, using agreed behavioral test seams and reproducible submission evidence.
---

# Deliver a small project

Read the assignment brief, working records, existing code, and repository guidance. Follow [small-project-skills](../small-project-skills/SKILL.md) for shared record conventions. If architecture or test scope is unresolved, use [small-project-plan](../small-project-plan/SKILL.md) for that gap; preserve completed decisions and continue independent work.

## Implement in vertical slices

Build the thinnest real end-to-end journey first. Integrate required infrastructure early enough to expose setup and communication failures. Keep frontend loading, empty, validation, success, and error states aligned with actual backend behavior where applicable.

Read [tdd](../tdd/SKILL.md), [tests.md](../tdd/tests.md), and [mocking.md](../tdd/mocking.md) before test implementation. Follow the unchanged TDD rules: confirmed seams, public behavior, independent expected values, and one red test followed by its implementation. Observe the relevant failure before trusting the test. Infrastructure or visual work outside that loop still requires appropriate execution or visual verification. Use [codebase-design](../codebase-design/SKILL.md) for interface choices and [diagnosing-bugs](../diagnosing-bugs/SKILL.md) for difficult failures.

Run targeted tests and type checks as changes warrant. At each meaningful slice, demonstrate the integrated result, update acceptance status with actual evidence, and record newly consequential decisions. Summarize the request path and tests for the human to inspect; offer deeper explanation without blocking routine work.

Parallel work is optional and follows the host's delegation rules. Where authorized, establish contracts and ownership first, then integrate and verify the combined result. A passing isolated task is not evidence of integrated behavior.

## Review at a stable milestone

Pin the review scope to concrete changes or a revision; include uncommitted and new files when they belong to the submission. Inspect implementation and run checks rather than reviewing summaries alone. Keep the two review axes distinct:

- **Spec:** required behavior missing, partial, incorrect, or outside scope; link findings to the brief and acceptance criteria. If the brief is unavailable, report that limitation.
- **Engineering:** correctness, ownership and interfaces, relevant failure handling, test sensitivity, and repository standards. Treat design smells as judgments requiring a concrete consequence. Tool-enforced formatting belongs to tooling.

For each actionable finding identify the location, triggering scenario, consequence, and suitable correction. Fix material defects within the authorized scope, then rerun affected checks. Refactor at review when it improves clarity or correctness without introducing speculative requirements. Report remaining findings and unverified behavior explicitly. Commit only according to the user's and repository's instructions.

## Prepare the submission

Verify the documented startup in an isolated clean checkout or equivalent clean environment when available, with required configuration and seed data. Protect the user's working data. Exercise the main journey against the actual integrated system and run the project's appropriate final checks. Check runtime diagnostics and the meaningful failure behavior selected in the plan. Report any clean-environment verification that could not be performed.

Make the README sufficient for another person to configure, run, test, and demonstrate the system. Include an accurate architecture view, key trade-offs, and known limitations in the existing documentation structure. Link test evidence to acceptance criteria; distinguish automated results from manual checks. Keep secrets out of tracked artifacts.

Completion means required behavior is implemented or explicitly identified as incomplete, appropriate checks have executed with their results reported, startup instructions reflect reality, and decision records match the submitted code. Offer [small-project-defense](../small-project-defense/SKILL.md) for explanation and rehearsal. Submission to an external destination follows the user's authorization.

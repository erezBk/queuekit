---
name: small-project-skills
description: Coordinate a short end-to-end assignment using compact planning, high-level behavioral tests, focused implementation review, and preparation to explain or change the code.
---

# Small project skills

Use for a short assignment with a fixed deadline and a human accountable for the implementation. Optimize for a complete, verifiable system the human understands. Respect the actual brief, evaluation criteria, permitted AI use, and available time; service count and infrastructure follow requirements.

## Start or resume

Read repository guidance, the assignment brief, existing plan and decisions, and actual implementation status. Determine whether the request is discussion, planning, implementation, review, or rehearsal. Stay within that request. Resume from existing evidence rather than restarting the workflow.

Read the sibling skill relevant to the current phase:

- Unclear requirements, architecture, or test scope: [small-project-plan](../small-project-plan/SKILL.md).
- Building a slice, integrating, reviewing, or preparing submission: [small-project-delivery](../small-project-delivery/SKILL.md).
- Explaining decisions, tracing code, or practicing a live change: [small-project-defense](../small-project-defense/SKILL.md).

These skills are independently usable. Read only the current phase. For interface design consult [codebase-design](../codebase-design/SKILL.md); for test implementation follow [tdd](../tdd/SKILL.md); for a difficult bug follow [diagnosing-bugs](../diagnosing-bugs/SKILL.md). Read their supporting references when their instructions require it. If the harness has no skill invocation tool, read the linked files directly.

## Shared working record

Reuse existing project conventions. Otherwise keep the acceptance criteria, slices, assumptions, and agreed test seams in `docs/assignment-plan.md`, and consequential choices in `docs/decisions.md`. Create each only when it has content. Keep the README focused on running, testing, and demonstrating the project. Use a glossary only when domain language needs clarification. An issue tracker, branch graph, and separate ADRs are optional, not prerequisites.

Distinguish confirmed requirements, human decisions, agent recommendations, and unresolved assumptions. Persist decisions and evidence needed to resume; a chat explanation alone is insufficient. Match records to implemented behavior and executed checks, including omissions and limitations.

## Human ownership

Ask about material ambiguities and consequential trade-offs early, with a recommendation and a concrete example. Continue independent work while awaiting answers. Follow prior authorization for routine implementation choices. Test seams must be confirmed as required by TDD; retain confirmed scope across sessions and ask again only for new or changed seams.

Offer short code walkthroughs at meaningful milestones without making implementation wait for a lesson. Reserve time within the actual deadline for integration, clean startup, review, and human understanding. Reduce optional scope when time is short; keep required behavior and verification visible.

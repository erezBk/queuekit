---
name: small-project-plan
description: Turn a short assignment brief into a compact acceptance plan, architectural decisions, vertical slices, and an agreed high-level test scope.
---

# Plan a small project

Read the brief and existing code before proposing architecture. Reuse the working-record conventions in [small-project-skills](../small-project-skills/SKILL.md). Produce a reviewable plan; planning alone does not authorize implementation.

## Resolve the decisions that affect delivery

Extract required outcomes, technical constraints, submission requirements, deadline, and evaluation criteria. Separate mandatory work from optional improvements. Ask a small batch of independent questions only where the answers materially affect correctness, scope, architecture, or testing. Give recommendations; retain unanswered assumptions explicitly rather than treating silence as agreement.

Compare plausible architectures against the brief, implementation cost, failure behavior, and ease of explanation. For each consequential choice record: requirement or constraint, chosen approach, meaningful alternative, reason, accepted cost, and evidence to obtain. Keep the record proportional to the decision. Create a separate ADR only if project conventions or the decision justify it.

For distributed systems, settle responsibility and data ownership, request/event contracts, consistency expectations, and relevant failure behavior. Introduce queues, retries, idempotency, gateways, or orchestration only when a named requirement or demonstrated risk earns them. If the brief mandates microservices, honor it; otherwise evaluate whether distribution pays for its complexity. Use [codebase-design](../codebase-design/SKILL.md) when shaping interfaces.

## Plan behavior and tests together

Write observable acceptance criteria, then a small sequence of end-to-end slices. Start with a thin real journey through the frontend, backend, and persistence when these are required. A slice ends in demonstrable behavior and evidence, rather than a completed technical layer. Identify dependencies and integration risks before delegating or starting independent work.

Read [tdd](../tdd/SKILL.md) and its test and mocking references. Propose the highest practical public seams that exercise real behavior. For each seam state:

- Behavior and acceptance criteria covered.
- Real dependencies and any substituted external systems.
- Failures it catches and important gaps it leaves.
- How it runs deterministically in the local environment and CI, if required.

Ask the human to confirm the seams before writing tests; prior confirmation remains valid. Prefer broad behavioral confidence with few stable seams. Add narrower business-rule tests when they provide useful precision or speed. Distinguish an HTTP integration test from a browser test: neither implies coverage of the other. Cover failure and concurrency cases according to the brief and actual architecture, rather than an exhaustive generic checklist.

## Finish planning

The plan is ready when required outcomes map to slices and proposed evidence, material assumptions are visible, architectural choices have reasons and accepted costs, and test scope has an explicit confirmation status. Separate a ready plan from permission to implement. If the user already requested implementation, proceed on independent work and then confirmed seams without another general approval checkpoint.

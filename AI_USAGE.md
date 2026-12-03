# AI Tool Usage

## Tools I Used

- OpenAI Codex: read the assignment and local project skills, extracted requirements,
  and created the initial project scaffold and documentation placeholders.

## What Helped Most

Codex selected and locked compatible tooling from current official sources, built
the shared application image and Compose environment, and ran disposable real-service
probes, including priority and restart persistence in an isolated fresh project.

## What I Had to Fix

The initial smoke cleanup used `if-unused=True`, unsupported by quorum queues.
Real execution exposed it; cleanup now targets the unique run-owned queue without
that flag. An implicit Compose project-name mismatch was also corrected with an
explicit default name.

## What AI Struggled With

Initial version selection used Python 3.14 before confirming 3.15 client wheels.
The final compatibility check corrected the pin to Python 3.15.2 and reran all
smoke scenarios. Host Python certificate discovery and old uv caused setup friction;
verified system curl and a temporary pinned uv binary avoided host configuration changes.

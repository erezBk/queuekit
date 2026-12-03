# QueueKit

A distributed background job processing assignment for Python 3.11+.

Status: scaffold only. Application behavior, dependencies, and container setup are not implemented yet.

## Project structure

```text
.
├── README.md
├── AI_USAGE.md
├── DECISIONS.md
├── Dockerfile
├── docker-compose.yml
├── docs/
│   ├── assignment-plan.md
│   ├── system-design.md
│   ├── open-design-questions.md
│   └── design-questions/
├── src/
│   └── queuekit/
│       ├── __init__.py
│       ├── api.py
│       └── worker.py
└── tests/
    └── README.md
```

## Run the project

Pending framework, database, queue, and dependency-management decisions.
The Docker files are placeholders and cannot run the system yet.

## Run tests

Pending agreement on behavioral test scope and tooling. No tests exist yet.

## Submit a test job

An example request will be added once the HTTP contract is agreed.

## Architecture overview

The assignment requires an API service, a queue/cache, a separate worker process,
and a relational database for job state and results. Implementation choices remain open.

See [the current system design](docs/system-design.md) for agreed behavior,
[the assignment plan](docs/assignment-plan.md) for requirements and open questions,
and [design decisions](DECISIONS.md) for decisions as they are made.

# Tests

No tests are implemented yet. Agree on behavioral seams before writing tests.

The assignment requires at least six meaningful tests covering:

- Job submission and retrieval.
- Job completion flow.
- Job failure and retry.
- Cancellation.
- Idempotency.
- Priority ordering.

Additional failure and concurrency coverage will follow the agreed architecture.

Spec 00 infrastructure probes live in `scripts/`, outside application tests.
Run `sh scripts/check-environment.sh`; see README for restart/isolation details.
They verify real client/service compatibility and persistence, not lifecycle behavior.

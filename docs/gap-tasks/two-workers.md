# Demonstrate two concurrent worker processes

## Goal

Close the verification gap for the assignment's Multiple concurrent workers item.
Prove two real worker processes execute different jobs simultaneously, with one
owner per job. No autoscaler or new runtime feature is required.

## Existing code to reuse

- tests/test_recovery_process.py: real HTTP/process/DB/broker harness and worker spawning.
- tests/gated_worker.py: gates only mock action completion; receive/claim/lease/finalization are production code.
- tests/test_persistence.py: two worker identities race one atomic claim.
- tests/test_control_transport.py: deterministic single-worker priority/backlog proof.
- Store.inspect and structured output: diagnostic attempt/worker ownership evidence.

## Proposed behavioral demonstration

1. Own a disposable database/queue and start real API/maintenance plus two workers.
2. Submit A and B through HTTP; wait for two action-gate arrivals without releasing either.
3. Accept either arrival order. Current arrived(job_id) assumes ordering; adapt the
   test helper to collect an unordered set, without changing production handlers.
4. Observe both jobs PROCESSING while held. Through the approved Store diagnostic
   boundary verify distinct worker IDs and one committed attempt per job. HTTP
   proves observable processing state; Store separately proves private ownership.
5. Submit C while both are held; verify C remains PENDING and no third action gate
   opens. Avoid an arbitrary sleep as the sole evidence; use broker-selectable
   backlog plus explicit gates/controlled observation.
6. Release A/B, release C when it arrives, then observe all results through HTTP.
   Verify exactly one successful attempt each in this healthy scenario.
7. Add a duplicate-prompt contention case only if it earns independent coverage;
   reuse existing atomic-claim evidence rather than duplicating tests for counts.

## Completion evidence

Deterministic process test, reproducible README demonstration of a manually sized
worker pool, and a full isolated regression gate. State that concurrency does not
imply global completion ordering, throughput benchmarks or autoscaling. A normal
Compose demo can show two workers and a real burst; action gates supply reliable
proof. Do not assert speed ratios for short random mock jobs.

## Scope/confirmation

User requested this task be prepared for a future implementation session. No code
was changed here. Existing real HTTP/process/Store/transport seams were approved;
confirm any materially expanded controls. Gates must be released and all owned
processes/queues/databases cleaned on success or failure.

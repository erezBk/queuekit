# AI Tool Usage

## Tools I Used

**OpenAI Codex**.

## What Helped Most

- Being able to learn and reason about any part in the system.
- Being able to get a clear look at the trade-offs 
- Being able to ask again and again until I understand
- Being able to get a full implementation from an agreed contract. Still amazes me. 

## What I Had to Fix
All My fixing was during the design discussions.
The design discussions took more than a day. 
Naturally, during back and forth, I kept navigating and sometimes chose to fix the path we are heading. Most of the time, it was due to me remembering the assignment better, and so Codex suggested several times things that were not part of the requirements. I recognized it and brought it in front of him. 
One specific example that I can remember is that it offered to persist the job logs in the database and Recommended to make it part of the transaction, so if it fails, the entire transaction fails. I course-corrected him that in our system, Failed log should not fail the transaction Also, that the assignment doesn't require persisting the logs. He realized the mistake, and we course-corrected. 

## What AI Struggled With
### CODEX: 
- **Library and runtime details:** initial assumptions about migration rollback
  layout, quorum queue cleanup and the driver's cancellation latency needed actual
  source/documentation checks and real execution. Driver cleanup could outlive an
  operation timeout; health collection therefore uses a killable probe subprocess,
  and workers supervise lease validity independently.
- **Verification harness correctness:** earlier gates exposed an unmigrated test DB,
  an ephemeral API port changing on restart and one-off containers surviving normal
  Compose teardown. The harness was corrected and rerun; failed/interrupted gates
  were not counted as completed verification.
- **Scope and documentation:** accumulated notes became repetitive and retained
  obsolete provisional statements. The submission documents were consolidated
  around implemented behavior, explicit limits and concrete examples. Optional
  designs were not treated as completed features.
### EREZ:
From my perspective, he was a champ.



# Priority aging / starvation prevention

Explicitly deferred by the user. Implement only after mandatory requirements are
complete and time allows. Initial policy remains strict base-priority ordering,
non-preemptive, within the agreed publication/queue visibility scope.

Accepted limitation: sustained higher-priority load can indefinitely delay lower-
priority work. Candidate improvement: retain submitted base priority but increase
effective priority with eligible waiting time, with oldest-waiting tie handling.
Weighted service is another option. Both trade strict urgency for fairness.

Before implementation define priority range, aging interval/cap, age origin and
retry resets, duplicate handling, and how publication/dequeue enforce effective
ordering. Changing only the DB field cannot reorder queued prompts. No numeric
values or fairness guarantee selected.

Reasoning: [priority discussion](../design-questions/05-priority.md#discussion-starvation-and-priority-aging).

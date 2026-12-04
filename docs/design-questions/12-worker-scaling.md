# Queue-load worker scaling

Status: discussion/proposal only, 2026-12-04. No autoscaling policy is currently
agreed or implemented. User asked whether a load-responsive policy would be an
impressive, relatively easy extension while asking for future-session task notes.

[Candidate implementation handoff](../gap-tasks/autoscaling.md) holds the detailed
scope and follow-ups for this topic. It proposes a separate optional controller,
bounded worker capacity, sustained-load scale-out, cooldown/hysteresis, freeze on
unknown metrics and conservative empty-backlog/all-idle scale-in. None is accepted.
The first unresolved architecture choice is who owns process/container lifecycle;
a policy formula alone does not start or stop workers.

Trade-off: a real backlog → extra capacity → quiet-period reduction is observable
and useful, but lifecycle control/draining and deterministic verification add work
beyond the two-worker proof. Default recommendation is to first prove existing
concurrency and keep this an explicitly optional addition outside assignment lists.
No production tuning, HA, UI changes or performance guarantee is implied.

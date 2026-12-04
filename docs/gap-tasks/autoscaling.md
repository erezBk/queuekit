## Explicitly deferred for the current session — 2026-12-04

User instructed not to implement autoscaling in this session, superseding the
initial four-gap implementation request for this task only. No autoscaler source,
tests or controls implemented. The host-side controller proposal remains unaccepted;
see [discussion](../design-questions/12-worker-scaling.md#current-session-deferral--2026-12-04).
The earlier handoff below is retained for future context.

# Optional proposal: scale workers with queue load

Status: user asked whether this could be impressive and relatively easy. No policy,
thresholds, process-control mechanism or implementation is accepted. It is outside
the assignment's Must/Should/Nice lists. Preparing this handoff does not authorize
implementation in this session.

## Value and scope

A visible backlog causing more workers to start, followed by a quiet period and
capacity reduction, is a useful demo. Policy arithmetic is small; reliable process
lifecycle control is additional work. Keep this separate from proving two workers.

## Recommended direction to discuss

One optional controller outside API and maintenance manages the execution-worker
replica count. Keep API and the single maintenance process independent. For the
local Compose deployment, a host-side controller is a candidate; do not give the
API Docker access or silently nest uncontrolled children in each worker. A local
async supervisor is an alternative, but changes the deployment's process model.
Select the owner/actuator before implementation.

Use DB logical PENDING work and fresh busy capacity as inputs. RabbitMQ ready depth
counts duplicate/stale prompts and is not unique runnable job count. DB backlog
also includes work awaiting publication: verify dependencies and do not pretend
more workers fix a blocked publisher. Future SCHEDULED jobs are not current demand.

Bound the pool with configurable min/max workers; require sustained load for
scale-out and a longer quiet window for scale-in. Use cooldown/hysteresis and
one controller decision at a time. Freeze changes when required metrics are
unknown/dependencies are down; unknown is not zero. Sample timing and thresholds
need explicit agreement and should be labeled demo settings, not measured tuning.

For a deliberately conservative first version, scale in only when backlog is empty
and all managed workers have remained idle for the quiet window. This avoids
choosing an arbitrary busy replica to stop; it also delays reclaiming unused
capacity while any job is active. Presence is observational, so shutdown must still
use existing stop-receiving/drain/lease-recovery safety if a race starts work.

## Evidence to agree

A sustained burst grows the pool within bounds; held jobs actually execute in
parallel; stable low load does not flap capacity; quiet demand eventually returns
to minimum; unknown metrics do not remove workers; shutdown races preserve durable
recovery. Controller restart reconciles actual replicas rather than assuming the
previous desired count. Show real composed lifecycle behavior, not just a UI count.
Test policy deterministically and actuator behavior through real process/Compose
controls; those expanded seams need confirmation. No HA controller or production
load/SLO claim is implied. No frontend changes are implied.

Before selecting this enhancement, weigh its lifecycle/testing cost against closing
the named assignment features and retaining time for final submission checks.

"""Causally gated worker death, resumption and bounded supervision through HTTP."""

import asyncio
import json

import pytest
from test_http import request, running_api
from test_recovery_process import processes, wait_status

from queuekit.persistence import Store

BODY = {"type": "batch", "payload": {"items": ["same", "same", "same"]}}


async def event(arrived, job, index, phase, attempt=1, cycle=1):
    reader, writer = await arrived(job["id"])
    observed = json.loads(await asyncio.wait_for(reader.readline(), 2))
    assert observed == {
        "job_id": job["id"],
        "cycle": cycle,
        "attempt": attempt,
        "index": index,
        "phase": phase,
    }
    return reader, writer


async def release(gate):
    reader, writer = gate
    writer.write(b"release\n")
    await writer.drain()
    assert await asyncio.wait_for(reader.readline(), 4) == b"progressing\n"


async def finish_items(arrived, job, start, attempt=1, cycle=1):
    for index in range(start, len(job["payload"]["items"])):
        for phase in ("before_action", "after_action", "after_checkpoint"):
            await release(await event(arrived, job, index, phase, attempt, cycle))


@pytest.mark.parametrize("boundary", ["after_action", "after_checkpoint"])
def test_real_death_repeats_only_uncheckpointed_item(isolated_database, boundary):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, _, _):
            with running_api(env) as api:
                job = request(api, "/jobs", BODY)[1]
                await spawn("maintenance")
                worker = await spawn("batch")
                await release(await event(arrived, job, 0, "before_action"))
                action = await event(arrived, job, 0, "after_action")
                if boundary == "after_checkpoint":
                    await release(action)
                    await event(arrived, job, 0, "after_checkpoint")
                current = request(api, f"/jobs/{job['id']}")[1]
                count = 1 if boundary == "after_checkpoint" else 0
                assert current["progress"] == {
                    "completed_items": count,
                    "total_items": 3,
                    "percent": 33.33 if count else 0,
                }
                listed = request(api, "/jobs?type=batch")[1]["items"]
                assert listed == [current]
                worker.kill()
                await worker.wait()
                await wait_status(api, job["id"], "pending")
                await spawn("batch")
                await finish_items(arrived, job, count, attempt=2)
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 2
                assert done["result"] == {"total_items": 3, "processed_items": 3}
                history = (await Store().inspect(job["id"]))["attempts"]
                assert [a["outcome"] for a in history] == ["lease_expired", "completed"]
                assert history[0]["ownership_token"] != history[1]["ownership_token"]

    asyncio.run(scenario())


@pytest.mark.parametrize("exhausted", [False, True])
def test_final_checkpoint_gap_claims_or_exhausts_then_manual_reset(isolated_database, exhausted):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, _, _):
            if exhausted:
                env["QUEUEKIT_MAX_ATTEMPTS"] = "1"
            with running_api(env) as api:
                job = request(api, "/jobs", dict(BODY, payload={"items": ["A"]}))[1]
                await spawn("maintenance")
                worker = await spawn("batch")
                for phase in ("before_action", "after_action"):
                    await release(await event(arrived, job, 0, phase))
                await event(arrived, job, 0, "after_checkpoint")
                current = request(api, f"/jobs/{job['id']}")[1]
                assert current["status"] == "processing" and current["result"] is None
                assert current["progress"]["percent"] == 100
                worker.kill()
                await worker.wait()
                await wait_status(api, job["id"], "failed" if exhausted else "pending")
                await spawn("batch")
                if exhausted:
                    failed = request(api, f"/jobs/{job['id']}")[1]
                    assert failed["progress"]["percent"] == 100 and failed["attempts"] == 1
                    assert (
                        request(api, f"/jobs/{job['id']}/retry", {"expected_retry_cycle": 2})[0]
                        == 409
                    )
                    status, reset, _ = request(
                        api, f"/jobs/{job['id']}/retry", {"expected_retry_cycle": 1}
                    )
                    assert status == 200 and reset["progress"]["completed_items"] == 0
                    gate = await event(arrived, job, 0, "before_action", cycle=2)
                    current = request(api, f"/jobs/{job['id']}")[1]
                    assert current["attempts"] == 1 and current["retry_cycle"] == 2
                    assert current["progress"]["completed_items"] == 0
                    await release(gate)
                    for phase in ("after_action", "after_checkpoint"):
                        await release(await event(arrived, job, 0, phase, cycle=2))
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == (1 if exhausted else 2)
                assert done["result"] == {"total_items": 1, "processed_items": 1}
                history = (await Store().inspect(job["id"]))["attempts"]
                assert [a["outcome"] for a in history] == ["lease_expired", "completed"]

    asyncio.run(scenario())


@pytest.mark.parametrize("rollback", [False, True])
def test_worker_reconciles_checkpoint_reply_loss_without_action_replay(isolated_database, rollback):
    from faults import commit_fault
    from psycopg.conninfo import conninfo_to_dict
    from test_recovery_process import wait_log

    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, logs):
            with running_api(env) as api:
                job = request(api, "/jobs", BODY)[1]
                await publish(job)
                # Only the checkpoint transaction loses its COMMIT response. All
                # other traffic, including heartbeat and serialized reads, is real.
                async with commit_fault(
                    1,
                    "UPDATE",
                    "jobs",
                    "completed_item_count",
                    rollback=rollback,
                    query_contains="SET completed_item_count=",
                ) as fault:
                    dsn, forwarded, controller, lock_id, finished = fault
                    params = conninfo_to_dict(dsn)
                    await spawn(
                        "batch", PGHOST=params["host"], PGPORT=params["port"], PGSSLMODE="disable"
                    )
                    await release(await event(arrived, job, 0, "before_action"))
                    await release(await event(arrived, job, 0, "after_action"))
                    await asyncio.wait_for(forwarded.wait(), 3)
                    await wait_log(logs, "ownership_paused")
                    await asyncio.sleep(0.15)
                    # No subsequent item or checkpoint-confirmed gate can arrive
                    # while the original transaction still owns the row lock.
                    pending = asyncio.create_task(arrived(job["id"]))
                    await asyncio.sleep(0.15)
                    assert not pending.done()
                    await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
                    await asyncio.wait_for(finished.wait(), 3)
                    reader, writer = await asyncio.wait_for(pending, 4)
                    observed = json.loads(await reader.readline())
                    assert observed["phase"] == "after_checkpoint" and observed["index"] == 0
                    await release((reader, writer))
                    await finish_items(arrived, job, 1)
                    done = await wait_status(api, job["id"], "completed")
                    assert done["attempts"] == 1 and done["progress"]["completed_items"] == 3
                    assert len((await Store().inspect(job["id"]))["attempts"]) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("bounded", [False, True])
def test_batch_drain_keeps_heartbeats_or_stops_without_false_failure(isolated_database, bounded):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", dict(BODY, payload={"items": ["A"]}))[1]
                await publish(job)
                worker = await spawn("batch", QUEUEKIT_DRAIN_SECONDS=".5" if bounded else "6")
                await release(await event(arrived, job, 0, "before_action"))
                gate = await event(arrived, job, 0, "after_action")
                await asyncio.sleep(3.3)  # Gate spans the original 3s lease; renewal must run.
                assert request(api, f"/jobs/{job['id']}")[1]["attempts"] == 1
                worker.terminate()
                if bounded:
                    await asyncio.wait_for(worker.wait(), 3)
                    current = request(api, f"/jobs/{job['id']}")[1]
                    assert current["status"] == "processing" and current["error"] is None
                    assert current["progress"]["completed_items"] == 0
                    await spawn("maintenance")
                    recovered = await wait_status(api, job["id"], "scheduled")
                    assert recovered["error"]["code"] == "lease_expired"
                else:
                    await release(gate)
                    await release(await event(arrived, job, 0, "after_checkpoint"))
                    await asyncio.wait_for(worker.wait(), 8)
                    assert (await wait_status(api, job["id"], "completed"))["attempts"] == 1
                assert worker.returncode == 0

    asyncio.run(scenario())


def test_observed_database_loss_blocks_checkpoint_and_next_item(isolated_database):
    from faults import database_gate
    from test_recovery_process import wait_log

    async def scenario():
        async with (
            processes() as (_, env, spawn, arrived, publish, logs),
            database_gate() as (port, state, interrupt),
        ):
            with running_api(env) as api:
                job = request(api, "/jobs", BODY)[1]
                await publish(job)
                await spawn("batch", PGHOST="127.0.0.1", PGPORT=str(port), PGSSLMODE="disable")
                await release(await event(arrived, job, 0, "before_action"))
                reader, writer = await event(arrived, job, 0, "after_action")
                interrupt()
                await wait_log(logs, "ownership_paused")
                writer.write(b"release\n")
                await writer.drain()
                progress = asyncio.create_task(reader.readline())
                await asyncio.sleep(0.2)
                assert not progress.done()
                assert request(api, f"/jobs/{job['id']}")[1]["progress"]["completed_items"] == 0
                state["online"] = True
                assert await asyncio.wait_for(progress, 3) == b"progressing\n"
                await release(await event(arrived, job, 0, "after_checkpoint"))
                await finish_items(arrived, job, 1)
                assert (await wait_status(api, job["id"], "completed"))["attempts"] == 1

    asyncio.run(scenario())

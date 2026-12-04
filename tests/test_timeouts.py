"""Runtime budgets through existing real HTTP/process/Store/action gate seams."""

import asyncio

import pytest
from test_batch_process import BODY, event, finish_items, release
from test_http import EMAIL, request, running_api
from test_recovery_process import processes, wait_log, wait_status

from queuekit.persistence import Store


def test_renewing_action_times_out_and_uses_normal_retry_budget(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("worker", QUEUEKIT_JOB_TIMEOUT_SECONDS="4")
                await arrived(job["id"])
                scheduled = await wait_status(api, job["id"], "scheduled")
                assert scheduled["attempts"] == 1
                assert scheduled["error"] == {
                    "code": "execution_timeout",
                    "message": "Job execution exceeded its runtime limit.",
                }
                history = (await Store().inspect(job["id"]))["attempts"]
                assert len(history) == 1
                assert history[0]["outcome"] == "failed"
                assert history[0]["error"] == scheduled["error"]
                assert worker.returncode is None
                await spawn("maintenance")
                for attempt in (2, 3):
                    await arrived(job["id"])
                    current = await wait_status(
                        api, job["id"], "scheduled" if attempt == 2 else "failed"
                    )
                    assert current["attempts"] == attempt
                    assert current["error"]["code"] == "execution_timeout"
                history = (await Store().inspect(job["id"]))["attempts"]
                assert [a["outcome"] for a in history] == ["failed"] * 3
                assert all(a["error"]["code"] == "execution_timeout" for a in history)

    asyncio.run(scenario())


def test_below_budget_action_completes_without_timeout(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                await spawn("worker", QUEUEKIT_JOB_TIMEOUT_SECONDS="5")
                _, writer = await arrived(job["id"])
                writer.write(b"release\n")
                await writer.drain()
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 1 and done["error"] is None
                history = (await Store().inspect(job["id"]))["attempts"]
                assert [a["outcome"] for a in history] == ["completed"]

    asyncio.run(scenario())


def test_batch_timeout_keeps_checkpoint_and_retry_resumes_prefix(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", BODY)[1]
                await publish(job)
                await spawn("batch", QUEUEKIT_JOB_TIMEOUT_SECONDS="4")
                for phase in ("before_action", "after_action", "after_checkpoint"):
                    await release(await event(arrived, job, 0, phase))
                await event(arrived, job, 1, "before_action")
                timed_out = await wait_status(api, job["id"], "scheduled")
                assert timed_out["error"]["code"] == "execution_timeout"
                assert timed_out["progress"]["completed_items"] == 1
                await spawn("maintenance")
                await finish_items(arrived, job, 1, attempt=2)
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 2
                history = (await Store().inspect(job["id"]))["attempts"]
                assert [a["outcome"] for a in history] == ["failed", "completed"]
                assert history[0]["error"]["code"] == "execution_timeout"

    asyncio.run(scenario())


@pytest.mark.parametrize("rollback", [False, True])
def test_completion_commit_uncertainty_outlives_execution_budget(isolated_database, rollback):
    from faults import commit_fault
    from psycopg.conninfo import conninfo_to_dict

    async def scenario():
        async with processes() as (_, env, spawn, _, publish, logs):
            with running_api(env) as api:
                body = dict(BODY, payload={"items": ["A"]})
                job = request(api, "/jobs", body)[1]
                await publish(job)
                async with commit_fault(
                    "completed",
                    "UPDATE",
                    "jobs",
                    "status",
                    rollback=rollback,
                    query_contains="SET status='completed'",
                ) as fault:
                    dsn, forwarded, controller, lock_id, finished = fault
                    params = conninfo_to_dict(dsn)
                    worker = await spawn(
                        "production_worker",
                        PGHOST=params["host"],
                        PGPORT=params["port"],
                        PGSSLMODE="disable",
                        QUEUEKIT_JOB_TIMEOUT_SECONDS="1",
                        QUEUEKIT_LEASE_SECONDS="12",
                    )
                    await asyncio.wait_for(forwarded.wait(), 8)
                    # The real completion COMMIT is in flight: execution has ended.
                    # Hold it beyond a whole runtime allowance, then release it.
                    await wait_log(logs, "ownership_paused")
                    await asyncio.sleep(1.1)
                    await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
                    await asyncio.wait_for(finished.wait(), 3)
                    done = await wait_status(api, job["id"], "completed")
                    assert done["attempts"] == 1 and done["error"] is None
                    history = (await Store().inspect(job["id"]))["attempts"]
                    assert [a["outcome"] for a in history] == ["completed"]
                    assert worker.returncode is None

    asyncio.run(scenario())


def test_shorter_drain_abandons_instead_of_recording_execution_timeout(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn(
                    "worker", QUEUEKIT_JOB_TIMEOUT_SECONDS="4", QUEUEKIT_DRAIN_SECONDS=".3"
                )
                await arrived(job["id"])
                worker.terminate()
                await asyncio.wait_for(worker.wait(), 3)
                assert worker.returncode == 0
                history = (await Store().inspect(job["id"]))["attempts"]
                assert len(history) == 1 and history[0]["outcome"] is None
                await spawn("maintenance")
                recovered = await wait_status(api, job["id"], "scheduled")
                assert recovered["error"]["code"] == "lease_expired"
                assert recovered["attempts"] == 1

    asyncio.run(scenario())


def test_lost_owner_cannot_record_timeout_after_recovery(isolated_database):
    from test_recovery import expire

    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, logs):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                await spawn("worker", QUEUEKIT_JOB_TIMEOUT_SECONDS="4")
                await arrived(job["id"])
                token = (await Store().inspect(job["id"]))["attempts"][0]["ownership_token"]
                await expire(job["id"])
                await wait_log(logs, '"error_type": "OwnershipLost"')
                assert await Store().recover(job["id"], token)
                snapshot = await Store().inspect(job["id"])
                assert snapshot["attempts"][0]["outcome"] == "lease_expired"
                assert not await Store().fail(
                    job["id"],
                    token,
                    {
                        "code": "execution_timeout",
                        "message": "Job execution exceeded its runtime limit.",
                    },
                )
                assert await Store().inspect(job["id"]) == snapshot

    asyncio.run(scenario())


def test_invalid_runtime_budgets_fail_process_startup():
    import os
    import subprocess
    import sys

    for value in ("0", "-1", "nan", "inf"):
        result = subprocess.run(
            [sys.executable, "-m", "queuekit.worker"],
            env=dict(os.environ, QUEUEKIT_JOB_TIMEOUT_SECONDS=value),
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert result.returncode != 0 and "ValueError" in result.stderr


def test_database_pause_counts_toward_budget_then_failure_waits_for_authority(isolated_database):
    from faults import database_gate

    async def scenario():
        async with (
            processes() as (_, env, spawn, arrived, publish, logs),
            database_gate() as (port, state, interrupt),
        ):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                await spawn(
                    "worker",
                    PGHOST="127.0.0.1",
                    PGPORT=str(port),
                    PGSSLMODE="disable",
                    QUEUEKIT_JOB_TIMEOUT_SECONDS="2",
                    QUEUEKIT_LEASE_SECONDS="12",
                    QUEUEKIT_OUTAGE_WAIT="8",
                )
                reader, _ = await arrived(job["id"])
                interrupt()
                await wait_log(logs, "ownership_paused")
                # Gate closure proves execution was cancelled while DB was down;
                # both ownership and outage bounds are longer than the runtime.
                assert await asyncio.wait_for(reader.readline(), 5) == b""
                current = request(api, f"/jobs/{job['id']}")[1]
                assert current["status"] == "processing" and current["error"] is None
                state["online"] = True
                timed_out = await wait_status(api, job["id"], "scheduled")
                assert timed_out["attempts"] == 1
                assert timed_out["error"]["code"] == "execution_timeout"

    asyncio.run(scenario())


@pytest.mark.parametrize("rollback", [False, True])
def test_checkpoint_uncertain_at_timeout_preserves_only_committed_prefix(
    isolated_database, rollback
):
    from faults import commit_fault
    from psycopg.conninfo import conninfo_to_dict

    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, logs):
            with running_api(env) as api:
                job = request(api, "/jobs", BODY)[1]
                await publish(job)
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
                    worker = await spawn(
                        "batch",
                        PGHOST=params["host"],
                        PGPORT=params["port"],
                        PGSSLMODE="disable",
                        QUEUEKIT_JOB_TIMEOUT_SECONDS="1",
                        QUEUEKIT_LEASE_SECONDS="12",
                    )
                    await release(await event(arrived, job, 0, "before_action"))
                    await release(await event(arrived, job, 0, "after_action"))
                    await asyncio.wait_for(forwarded.wait(), 3)
                    await wait_log(logs, "ownership_paused")
                    # The original checkpoint COMMIT holds the row lock beyond
                    # the execution allowance; failure must serialize after it.
                    await asyncio.sleep(1.1)
                    await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
                    await asyncio.wait_for(finished.wait(), 3)
                    timed_out = await wait_status(api, job["id"], "scheduled")
                    assert timed_out["error"]["code"] == "execution_timeout"
                    assert timed_out["progress"]["completed_items"] == (0 if rollback else 1)
                    history = (await Store().inspect(job["id"]))["attempts"]
                    assert len(history) == 1 and history[0]["outcome"] == "failed"
                    worker.terminate()
                    await asyncio.wait_for(worker.wait(), 3)
                await spawn("maintenance")
                await spawn("batch")
                await finish_items(arrived, job, 0 if rollback else 1, attempt=2)
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 2 and done["progress"]["completed_items"] == 3

    asyncio.run(scenario())

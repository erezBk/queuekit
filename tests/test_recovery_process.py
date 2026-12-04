"""Controlled real worker/maintenance processes, HTTP, PostgreSQL and RabbitMQ."""

import asyncio
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from uuid import uuid4

from test_http import EMAIL, request, running_api

from queuekit.broker import Broker
from queuekit.config import Settings
from queuekit.persistence import Store


@asynccontextmanager
async def processes():
    settings = Settings(queue=f"queuekit.recovery.{uuid4().hex}")
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=settings.queue,
        QUEUEKIT_TEST_PROGRESS_GATE="1",
        QUEUEKIT_LEASE_SECONDS="3",
        QUEUEKIT_HEARTBEAT_SECONDS=".3",
        QUEUEKIT_LEASE_MARGIN=".2",
        QUEUEKIT_DB_TIMEOUT=".5",
        QUEUEKIT_RECOVERY_INTERVAL=".1",
        QUEUEKIT_SCHEDULER_INTERVAL=".1",
        QUEUEKIT_RETRY_INTERVAL=".1",
        QUEUEKIT_RETRY_BASE_SECONDS=".5",
        QUEUEKIT_DRAIN_SECONDS="6",
    )
    children = []
    gates = asyncio.Queue()
    connections = []

    async def gate(reader, writer):
        connections.append(writer)
        job_id = (await reader.readline()).decode().strip()
        await gates.put((job_id, reader, writer))

    server = await asyncio.start_server(gate, "127.0.0.1", 0)
    port = str(server.sockets[0].getsockname()[1])
    with tempfile.TemporaryFile(mode="w+") as logs:

        async def spawn(role, **overrides):
            args = (
                ["tests/gated_worker.py", port]
                if role == "worker"
                else ["tests/batch_worker.py", port]
                if role == "batch"
                else ["-m", "queuekit.worker"]
                if role == "production_worker"
                else ["tests/faulty_worker.py"]
                if role == "faulty"
                else ["-m", "queuekit.maintenance"]
            )
            child = await asyncio.create_subprocess_exec(
                sys.executable,
                *args,
                env=dict(env, **overrides),
                stdout=logs,
                stderr=logs,
            )
            children.append(child)
            return child

        async def arrived(job_id=None):
            observed, reader, writer = await asyncio.wait_for(gates.get(), 12)
            if job_id is None:
                return observed, reader, writer
            assert observed == job_id
            return reader, writer

        async def publish(job):
            async with Broker(settings) as broker:
                await broker.publish(job["id"], job["priority"])

        try:
            yield settings, env, spawn, arrived, publish, logs
        except BaseException:
            logs.seek(0)
            print(logs.read())
            raise
        finally:
            for child in children:
                if child.returncode is None:
                    child.kill()
                await asyncio.wait_for(child.wait(), 8)
            server.close()
            for writer in connections:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), 2)
            await asyncio.wait_for(server.wait_closed(), 2)
            async with Broker(settings) as broker:
                await broker.queue.delete(if_unused=False, if_empty=False)


async def wait_status(api, job_id, status, seconds=12):
    async with asyncio.timeout(seconds):
        while True:
            code, job, _ = request(api, f"/jobs/{job_id}")
            assert code == 200
            if job["status"] == status:
                return job
            await asyncio.sleep(0.05)


def test_abrupt_death_is_recovered_without_old_delivery_then_normal_retry_completes(
    isolated_database,
):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("worker")
                await arrived(job["id"])  # Committed claim, ack, action entry.
                worker.kill()
                await worker.wait()
                assert request(api, f"/jobs/{job['id']}")[1]["attempts"] == 1
                await spawn("maintenance")
                scheduled = await wait_status(api, job["id"], "scheduled")
                assert scheduled["error"]["code"] == "lease_expired"
                assert scheduled["attempts"] == 1
                snapshot = await Store().inspect(job["id"])
                assert len(snapshot["intents"]) == 1
                await wait_status(api, job["id"], "pending")
                await spawn("worker")
                _, writer = await arrived(job["id"])
                writer.write(b"release\n")
                await writer.drain()
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 2
                history = (await Store().inspect(job["id"]))["attempts"]
                assert [a["outcome"] for a in history] == ["lease_expired", "completed"]

    asyncio.run(scenario())


def test_healthy_long_action_renews_and_graceful_drain_finishes_owned_work(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("worker")
                _, writer = await arrived(job["id"])
                await spawn("maintenance")
                # Hold across a complete lease duration, with recovery polling throughout.
                await asyncio.sleep(3.3)
                current = request(api, f"/jobs/{job['id']}")[1]
                assert (current["status"], current["attempts"]) == ("processing", 1)
                worker.terminate()
                writer.write(b"release\n")
                await writer.drain()
                await asyncio.wait_for(worker.wait(), 8)
                assert worker.returncode == 0
                assert (await wait_status(api, job["id"], "completed"))["attempts"] == 1

    asyncio.run(scenario())


def test_drain_bound_abandons_without_refund_and_maintenance_recovers(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("worker", QUEUEKIT_DRAIN_SECONDS=".5")
                await arrived(job["id"])
                worker.terminate()
                await asyncio.wait_for(worker.wait(), 3)
                assert worker.returncode == 0
                current = request(api, f"/jobs/{job['id']}")[1]
                assert (current["status"], current["attempts"]) == ("processing", 1)
                await spawn("maintenance")
                recovered = await wait_status(api, job["id"], "scheduled")
                assert recovered["attempts"] == 1 and recovered["error"]["code"] == "lease_expired"

    asyncio.run(scenario())


async def wait_log(logs, text):
    async with asyncio.timeout(8):
        while True:
            logs.seek(0)
            if text in logs.read():
                return
            await asyncio.sleep(0.05)


def test_brief_db_interruption_pauses_action_until_ownership_confirmation(isolated_database):
    from faults import database_gate

    async def scenario():
        async with (
            processes() as (_, env, spawn, arrived, publish, logs),
            database_gate() as (port, state, interrupt),
        ):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn(
                    "worker",
                    PGHOST="127.0.0.1",
                    PGPORT=str(port),
                    PGSSLMODE="disable",
                    QUEUEKIT_OUTAGE_WAIT="1.5",
                )
                reader, writer = await arrived(job["id"])
                interrupt()
                await wait_log(logs, "ownership_paused")
                writer.write(b"release\n")
                await writer.drain()
                progression = asyncio.create_task(reader.readline())
                await asyncio.sleep(0.2)
                assert not progression.done()  # No handler progression during observed DB loss.
                state["online"] = True
                assert await asyncio.wait_for(progression, 3) == b"progressing\n"
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 1 and worker.returncode is None

    asyncio.run(scenario())


def test_long_db_interruption_abandons_locally_then_reconnects_idle(isolated_database):
    from faults import database_gate

    async def scenario():
        async with (
            processes() as (_, env, spawn, arrived, publish, logs),
            database_gate() as (port, state, interrupt),
        ):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn(
                    "worker",
                    PGHOST="127.0.0.1",
                    PGPORT=str(port),
                    PGSSLMODE="disable",
                    QUEUEKIT_OUTAGE_WAIT=".6",
                )
                await arrived(job["id"])
                interrupt()
                await wait_log(logs, "ownership_paused")
                await wait_log(logs, '"error_type": "OwnershipLost"')
                assert request(api, f"/jobs/{job['id']}")[1]["status"] == "processing"
                assert worker.returncode is None
                state["online"] = True
                await spawn("maintenance")
                await wait_status(api, job["id"], "scheduled")
                _, writer = await arrived(job["id"])
                writer.write(b"release\n")
                await writer.drain()
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 2

    asyncio.run(scenario())


def test_unexpected_heartbeat_failure_is_visible_and_does_not_finalize(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, _, publish, logs):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("faulty")
                await asyncio.wait_for(worker.wait(), 8)
                assert worker.returncode != 0
                await wait_log(logs, '"event": "role_failed"')
                current = request(api, f"/jobs/{job['id']}")[1]
                assert (current["status"], current["attempts"]) == ("processing", 1)
                assert (await Store().inspect(job["id"]))["attempts"][0]["outcome"] is None

    asyncio.run(scenario())


def test_unexpected_recovery_invariant_failure_terminates_maintenance(isolated_database):
    import psycopg
    from test_recovery import expire

    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, logs):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("worker")
                await arrived(job["id"])
                worker.kill()
                await worker.wait()
                async with await psycopg.AsyncConnection.connect() as conn:
                    await conn.execute("DELETE FROM job_attempts WHERE job_id=%s", (job["id"],))
                await expire(job["id"])
                maintenance = await spawn("maintenance")
                await asyncio.wait_for(maintenance.wait(), 8)
                assert maintenance.returncode != 0
                await wait_log(logs, '"event": "role_failed"')
                assert request(api, f"/jobs/{job['id']}")[1]["status"] == "processing"

    asyncio.run(scenario())


def test_repeated_controlled_deaths_exhaust_three_attempts_then_guarded_retry(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                await spawn("maintenance")
                for number in (1, 2, 3):
                    worker = await spawn("worker")
                    await arrived(job["id"])
                    current = request(api, f"/jobs/{job['id']}")[1]
                    assert (current["status"], current["attempts"]) == ("processing", number)
                    worker.kill()
                    await worker.wait()
                    await wait_status(api, job["id"], "pending" if number < 3 else "failed")
                snapshot = await Store().inspect(job["id"])
                assert len(snapshot["intents"]) == 3
                assert [a["outcome"] for a in snapshot["attempts"]] == ["lease_expired"] * 3
                # Old and duplicate prompts must be retired without a fourth claim.
                await publish(job)
                worker = await spawn("worker")
                await asyncio.sleep(0.4)
                assert request(api, f"/jobs/{job['id']}")[1]["attempts"] == 3
                status, retried, _ = request(
                    api, f"/jobs/{job['id']}/retry", {"expected_retry_cycle": 1}
                )
                assert status == 200 and retried["retry_cycle"] == 2
                _, writer = await arrived(job["id"])
                writer.write(b"release\n")
                await writer.drain()
                done = await wait_status(api, job["id"], "completed")
                assert (done["attempts"], done["retry_cycle"]) == (1, 2)

    asyncio.run(scenario())


def test_unsafe_timing_and_invalid_recovery_intervals_fail_process_startup():
    import subprocess

    for overrides in (
        {"QUEUEKIT_PRESENCE_INTERVAL": "0"},
        {"QUEUEKIT_PRESENCE_INTERVAL": "nan"},
        {"QUEUEKIT_PRESENCE_STALE_SECONDS": "inf"},
        {"QUEUEKIT_PRESENCE_INTERVAL": "30", "QUEUEKIT_PRESENCE_STALE_SECONDS": "30"},
        {"QUEUEKIT_RECOVERY_INTERVAL": "0"},
        {"QUEUEKIT_RECOVERY_INTERVAL": "nan"},
        {"QUEUEKIT_RECOVERY_INTERVAL": "inf"},
        {"QUEUEKIT_LEASE_SECONDS": "16"},  # 10 heartbeat + 5 DB + 1 margin needs headroom.
    ):
        result = subprocess.run(
            [sys.executable, "-m", "queuekit.maintenance"],
            env=dict(os.environ, **overrides),
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert result.returncode != 0 and "ValueError" in result.stderr


def test_publisher_death_after_confirm_before_mark_restores_and_duplicates_safely(
    isolated_database,
):
    import psycopg

    async def scenario():
        async with processes() as (settings, env, spawn, arrived, _, _):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                async with await psycopg.AsyncConnection.connect() as control:
                    await control.execute(
                        "SELECT id FROM outbox WHERE job_id=%s FOR UPDATE", (job["id"],)
                    )
                    maintenance = await spawn("maintenance")
                    async with Broker(settings) as broker:
                        async with asyncio.timeout(8):
                            while True:
                                message = await broker.receive()
                                if message is not None:
                                    break
                                await asyncio.sleep(0.05)
                        assert message.body.decode() == job["id"]
                        # Receipt proves publication before the marking transaction can commit.
                        # Close without ack: transport must restore this delivery as well.
                    maintenance.kill()
                    await maintenance.wait()
                assert (await Store().inspect(job["id"]))["intents"][0]["published_at"] is None
                await spawn("maintenance")
                async with asyncio.timeout(8):
                    while True:
                        intents = (await Store().inspect(job["id"]))["intents"]
                        if intents[0]["published_at"]:
                            break
                        await asyncio.sleep(0.05)
                async with Broker(settings) as broker:
                    declared = await broker.channel.declare_queue(settings.queue, passive=True)
                    assert declared.declaration_result.message_count == 2
                await spawn("worker")
                _, writer = await arrived(job["id"])
                writer.write(b"release\n")
                await writer.drain()
                done = await wait_status(api, job["id"], "completed")
                assert done["attempts"] == 1
                async with Broker(settings) as broker:
                    async with asyncio.timeout(8):
                        while True:
                            declared = await broker.channel.declare_queue(
                                settings.queue, passive=True
                            )
                            if declared.declaration_result.message_count == 0:
                                break
                            await asyncio.sleep(0.05)
                assert len((await Store().inspect(job["id"]))["attempts"]) == 1

    asyncio.run(scenario())


def test_two_workers_hold_distinct_jobs_and_leave_third_selectable(isolated_database):
    async def scenario():
        async with processes() as (settings, env, spawn, arrived, publish, _):
            with running_api(env) as api:
                jobs = [request(api, "/jobs", EMAIL)[1] for _ in range(2)]
                for job in jobs:
                    await publish(job)
                await spawn("worker")
                await spawn("worker")
                held = [await arrived(), await arrived()]
                assert {entry[0] for entry in held} == {job["id"] for job in jobs}
                owners = set()
                for job in jobs:
                    current = request(api, f"/jobs/{job['id']}")[1]
                    assert (current["status"], current["attempts"]) == ("processing", 1)
                    history = (await Store().inspect(job["id"]))["attempts"]
                    assert len(history) == 1 and history[0]["outcome"] is None
                    owners.add(history[0]["worker_id"])
                assert len(owners) == 2
                third = request(api, "/jobs", EMAIL)[1]
                await publish(third)
                async with Broker(settings) as broker:
                    message = await broker.receive()
                    assert message is not None and message.body.decode() == third["id"]
                    assert await broker.receive() is None
                    # Closing restores the third prompt; both workers remain gated.
                assert request(api, f"/jobs/{third['id']}")[1]["status"] == "pending"
                for _, _, writer in held:
                    writer.write(b"release\n")
                    await writer.drain()
                _, writer = await arrived(third["id"])
                writer.write(b"release\n")
                await writer.drain()
                for job in [*jobs, third]:
                    done = await wait_status(api, job["id"], "completed")
                    assert done["attempts"] == 1
                    history = (await Store().inspect(job["id"]))["attempts"]
                    assert len(history) == 1 and history[0]["outcome"] == "completed"

    asyncio.run(scenario())

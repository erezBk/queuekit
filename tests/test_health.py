"""Diagnostic HTTP and passive broker behavior with real dependencies."""

import asyncio
import os
from uuid import uuid4

from test_http import request, running_api

from queuekit.config import Settings
from queuekit.persistence import Store


def test_health_exact_model_reports_no_capacity_and_zero_counts(isolated_database):
    # A missing queue must remain missing; connectivity is still up.
    env = dict(os.environ, QUEUEKIT_QUEUE=f"queuekit.absent.{uuid4().hex}")
    with running_api(env) as api:
        status, health, _ = request(api, "/health")
        assert status == 200
        assert set(health) == {
            "status",
            "checked_at",
            "reasons",
            "dependencies",
            "workers",
            "jobs",
            "queue",
            "outbox",
        }
        assert health["status"] == "degraded"
        assert health["dependencies"] == {
            "database": {"status": "up", "reason": None},
            "broker": {"status": "up", "reason": None},
        }
        assert health["workers"] == {"fresh": {"idle": 0, "busy": 0, "draining": 0}, "reason": None}
        assert health["jobs"] == {
            "counts": {
                "scheduled": 0,
                "pending": 0,
                "processing": 0,
                "completed": 0,
                "failed": 0,
                "cancelled": 0,
            },
            "reason": None,
        }
        assert health["outbox"] == {"outstanding_intents": 0, "reason": None}
        assert health["queue"] == {"ready_messages": None, "reason": "queue_missing"}
        assert health["reasons"] == ["no_active_workers", "queue_depth_unavailable"]
        assert request(api, "/health/live")[:2] == (200, {"status": "alive"})


def test_health_counts_prompt_copies_excludes_reservations_and_retains_capacity(isolated_database):
    from queuekit.broker import Broker

    async def scenario():
        settings = Settings(queue=f"queuekit.health.{uuid4().hex}")
        env = dict(
            os.environ,
            QUEUEKIT_QUEUE=settings.queue,
            QUEUEKIT_PRESENCE_INTERVAL="10",
            QUEUEKIT_PRESENCE_STALE_SECONDS="30",
        )
        worker = uuid4()
        await Store().report_presence(worker, "busy")
        async with Broker(settings) as broker:
            try:
                job = uuid4()
                for _ in range(3):
                    await broker.publish(job, 1)
                held = await broker.receive()
                assert held is not None
                with running_api(env) as api:
                    status, health, _ = await asyncio.to_thread(request, api, "/health")
                    assert status == 200 and health["status"] == "healthy"
                    assert health["queue"] == {"ready_messages": 2, "reason": None}
                    assert health["workers"]["fresh"] == {"idle": 0, "busy": 1, "draining": 0}
                    replies = await asyncio.gather(
                        *(asyncio.to_thread(request, api, "/health") for _ in range(12))
                    )
                    assert all(
                        code == 200 and value["status"] == "healthy" for code, value, _ in replies
                    )
                    await Store().report_presence(worker, "draining")
                    health = (await asyncio.to_thread(request, api, "/health"))[1]
                    assert health["status"] == "degraded"
                    assert health["reasons"] == ["no_active_workers"]
            finally:
                await broker.queue.delete(if_unused=False, if_empty=False)

    asyncio.run(scenario())


def test_concurrent_stalled_sql_probes_are_bounded_reaped_and_recover(isolated_database):
    import time

    async def scenario():
        active = set()
        tasks = set()
        peak = 0
        drained = asyncio.Event()
        stall = True

        async def proxy(reader, writer):
            nonlocal peak
            task = asyncio.current_task()
            tasks.add(task)
            upstream = None
            relay = None
            suppress = False
            drained.clear()
            active.add(writer)
            peak = max(peak, len(active))
            try:
                remote, upstream = await asyncio.open_connection(os.environ["PGHOST"], 5432)

                async def responses():
                    while data := await remote.read(65536):
                        if not suppress:
                            writer.write(data)
                            await writer.drain()

                relay = asyncio.create_task(responses())
                while data := await reader.read(65536):
                    # Lose SELECT's reply after a genuine authenticated connection.
                    if stall and b"SELECT 1" in data:
                        suppress = True
                    upstream.write(data)
                    await upstream.drain()
            finally:
                if relay:
                    relay.cancel()
                    await asyncio.gather(relay, return_exceptions=True)
                if upstream:
                    upstream.close()
                    await upstream.wait_closed()
                writer.close()
                await writer.wait_closed()
                active.discard(writer)
                if not active:
                    drained.set()
                tasks.discard(task)

        server = await asyncio.start_server(proxy, "127.0.0.1", 0)
        port = str(server.sockets[0].getsockname()[1])
        env = dict(os.environ, PGHOST="127.0.0.1", PGPORT=port, PGSSLMODE="disable")
        try:
            with running_api(env) as api:
                for _ in range(2):
                    started = time.monotonic()
                    replies = await asyncio.gather(
                        *(asyncio.to_thread(request, api, "/health") for _ in range(8))
                    )
                    elapsed = time.monotonic() - started
                    assert 4.5 < elapsed < 6
                    for status, health, _ in replies:
                        assert status == 503 and health["status"] == "unavailable"
                        assert health["dependencies"]["database"]["status"] == "unknown"
                        assert health["jobs"]["counts"] is None
                    assert request(api, "/health/live")[:2] == (200, {"status": "alive"})
                    await asyncio.wait_for(drained.wait(), 2)
                # Every batch shared one child/connection, and kill closed the wire.
                assert peak == 1
                stall = False
                status, health, _ = await asyncio.to_thread(request, api, "/health")
                assert status == 200 and health["dependencies"]["database"]["status"] == "up"
        finally:
            server.close()
            await server.wait_closed()
            for task in list(tasks):
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(scenario())


def test_successful_connectivity_is_distinct_from_blocked_statistics(isolated_database):
    import psycopg

    async def scenario():
        async with await psycopg.AsyncConnection.connect() as lock:
            await lock.execute("LOCK TABLE jobs IN ACCESS EXCLUSIVE MODE")
            with running_api() as api:
                status, health, _ = await asyncio.to_thread(request, api, "/health")
                assert status == 200 and health["status"] == "degraded"
                assert health["dependencies"]["database"] == {"status": "up", "reason": None}
                assert health["jobs"] == {"counts": None, "reason": "probe_timeout"}
                assert health["outbox"] == {"outstanding_intents": 0, "reason": None}
                assert health["workers"]["fresh"] == {"idle": 0, "busy": 0, "draining": 0}

    asyncio.run(scenario())

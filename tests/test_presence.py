"""Public presence writes and diagnostic observations against PostgreSQL."""

import asyncio
from uuid import uuid4

from queuekit.config import Settings
from queuekit.persistence import Store


def test_presence_reports_replace_mode_without_changing_identity(isolated_database):
    async def scenario():
        store = Store()
        worker = uuid4()
        await store.report_presence(worker, "idle")
        assert await store.worker_counts() == {"idle": 1, "busy": 0, "draining": 0}
        await store.report_presence(worker, "busy")
        await store.report_presence(worker, "busy")
        assert await store.worker_counts() == {"idle": 0, "busy": 1, "draining": 0}
        await store.report_presence(worker, "draining")
        assert await store.worker_counts() == {"idle": 0, "busy": 0, "draining": 1}

    asyncio.run(scenario())


def test_worker_reports_busy_and_draining_during_long_action(isolated_database):
    from test_http import EMAIL, request, running_api
    from test_recovery_process import processes

    async def expect_counts(expected):
        store = Store(Settings(presence_interval=0.1, presence_stale_seconds=0.6))
        async with asyncio.timeout(5):
            while True:
                if await store.worker_counts() == expected:
                    return
                await asyncio.sleep(0.05)

    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, _):
            env["QUEUEKIT_PRESENCE_INTERVAL"] = ".1"
            env["QUEUEKIT_PRESENCE_STALE_SECONDS"] = ".6"
            with running_api(env) as api:
                worker = await spawn("worker")
                await expect_counts({"idle": 1, "busy": 0, "draining": 0})
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                await arrived(job["id"])
                await expect_counts({"idle": 0, "busy": 1, "draining": 0})
                await asyncio.sleep(0.8)
                await expect_counts({"idle": 0, "busy": 1, "draining": 0})
                worker.terminate()
                await expect_counts({"idle": 0, "busy": 0, "draining": 1})

    asyncio.run(scenario())


def test_stale_rows_age_out_but_can_be_safely_reported_again(isolated_database):
    async def scenario():
        store = Store(Settings(presence_interval=0.05, presence_stale_seconds=0.2))
        worker = uuid4()
        await store.report_presence(worker, "idle")
        await asyncio.sleep(0.3)
        assert await store.worker_counts() == {"idle": 0, "busy": 0, "draining": 0}
        # The receive-availability probe must not refresh the old presence report.
        await store.register_worker(worker)
        assert await store.worker_counts() == {"idle": 0, "busy": 0, "draining": 0}
        await store.report_presence(worker, "busy")
        assert await store.worker_counts() == {"idle": 0, "busy": 1, "draining": 0}

    asyncio.run(scenario())


def test_blocked_presence_write_times_out_and_can_be_repeated(isolated_database):
    import time

    import psycopg

    async def scenario():
        store = Store(Settings(db_timeout=0.15))
        worker = uuid4()
        await store.report_presence(worker, "idle")
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute("SELECT id FROM workers WHERE id=%s FOR UPDATE", (worker,))
            started = time.monotonic()
            try:
                await store.report_presence(worker, "busy")
            except TimeoutError:
                pass
            else:
                raise AssertionError("The locked presence write unexpectedly completed")
            assert time.monotonic() - started < 0.8
            assert await store.worker_counts() == {"idle": 1, "busy": 0, "draining": 0}
        await store.report_presence(worker, "draining")
        assert await store.worker_counts() == {"idle": 0, "busy": 0, "draining": 1}

    asyncio.run(scenario())


def test_unexpected_reporting_failure_terminates_worker_visibly(isolated_database):
    import json
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "tests/faulty_presence_worker.py"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0
    events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith("{")]
    failed = next(e for e in events if e["event"] == "role_failed")
    assert failed["error_type"] == "RuntimeError" and failed["trace"]


def test_idle_shutdown_best_effort_reports_draining_without_waiting_for_staleness(
    isolated_database,
):
    import json

    from test_recovery_process import processes

    async def scenario():
        async with processes() as (_, _, spawn, _, _, logs):
            worker = await spawn("worker")
            async with asyncio.timeout(5):
                while True:
                    if (await Store().worker_counts())["idle"] == 1:
                        break
                    await asyncio.sleep(0.05)
            worker.terminate()
            await asyncio.wait_for(worker.wait(), 2)
            assert worker.returncode == 0
            assert await Store().worker_counts() == {"idle": 0, "busy": 0, "draining": 1}
            logs.seek(0)
            events = [json.loads(line) for line in logs.read().splitlines() if line.startswith("{")]
            assert any(e["event"] == "worker_mode" and e["state"] == "draining" for e in events)

    asyncio.run(scenario())


def test_late_uncertain_presence_cannot_overwrite_newer_mode(isolated_database):
    import psycopg
    from psycopg import sql

    async def scenario():
        store = Store(Settings(db_timeout=0.2))
        worker = uuid4()
        lock_id = uuid4().int % (2**62)
        await store.report_presence(worker, "idle")
        async with await psycopg.AsyncConnection.connect(autocommit=True) as control:
            await control.execute("SELECT pg_advisory_lock(%s)", (lock_id,))
            await control.execute(
                sql.SQL("""
                CREATE FUNCTION hold_presence() RETURNS trigger LANGUAGE plpgsql AS $fn$
                BEGIN
                    IF NEW.mode='busy' THEN PERFORM pg_advisory_xact_lock({}); END IF;
                    RETURN NEW;
                END $fn$;
                CREATE TRIGGER hold_presence BEFORE INSERT ON workers
                FOR EACH ROW EXECUTE FUNCTION hold_presence();
            """).format(sql.Literal(lock_id))
            )
            try:
                try:
                    await store.report_presence(worker, "busy")
                except TimeoutError:
                    pass
                else:
                    raise AssertionError("The controlled late report did not time out")
                await store.report_presence(worker, "draining")
                assert await store.worker_counts() == {"idle": 0, "busy": 0, "draining": 1}
            finally:
                await control.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            # Let the abandoned server-side statement finish after the newer report.
            async with asyncio.timeout(3):
                while True:
                    row = await (
                        await control.execute("""
                        SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
                        AND pid<>pg_backend_pid() AND state='active'
                    """)
                    ).fetchone()
                    if row[0] == 0:
                        break
                    await asyncio.sleep(0.02)
            assert await store.worker_counts() == {"idle": 0, "busy": 0, "draining": 1}

    asyncio.run(scenario())

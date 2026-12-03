"""Real HTTP, worker and maintenance with only mock webhook randomness controlled."""

import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from test_http import EMAIL, request, running_api

WEBHOOK = {"type": "webhook", "payload": {"url": "https://example.com/hook", "data": {}}}


@contextmanager
def roles(env, failures):
    with tempfile.TemporaryFile(mode="w+") as logs:
        processes = [
            subprocess.Popen(command, env=env, stdout=logs, stderr=logs)
            for command in (
                [sys.executable, "tests/controlled_worker.py", json.dumps(failures)],
                [sys.executable, "-m", "queuekit.maintenance"],
            )
        ]
        try:
            yield processes
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=18)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            logs.seek(0)
            print(logs.read())


def wait_job(api, job_id, predicate, processes=(), seconds=35):
    until = time.monotonic() + seconds
    current = None
    while time.monotonic() < until:
        status, current, _ = request(api, f"/jobs/{job_id}")
        assert status == 200
        assert all(process.poll() is None for process in processes), "Role exited unexpectedly"
        if predicate(current):
            return current
        time.sleep(0.1)
    pytest.fail(f"Job did not reach expected state: {current}")


def test_scheduled_email_and_webhook_backoff_exhaustion_and_manual_cycle():
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=f"queuekit.test.{uuid4().hex}",
        QUEUEKIT_RETRY_BASE_SECONDS="1",
        QUEUEKIT_SCHEDULER_INTERVAL="0.1",
    )
    with running_api(env) as api:
        later = dict(
            EMAIL, priority=3, scheduled_at=(datetime.now(UTC) + timedelta(seconds=4)).isoformat()
        )
        _, email, _ = request(api, "/jobs", later)
        assert email["status"] == "scheduled" and email["attempts"] == 0
        key = str(uuid4())
        _, transient, _ = request(api, "/jobs", dict(WEBHOOK, priority=3))
        _, exhausted, _ = request(api, "/jobs", dict(WEBHOOK, priority=3), key)
        failures = [[transient["id"], 1, 1]] + [[exhausted["id"], 1, n] for n in (1, 2, 3)]
        with roles(env, failures) as processes:
            waiting = wait_job(
                api, transient["id"], lambda j: j["status"] == "scheduled", processes
            )
            assert waiting["error"]["code"] == "simulated_failure" and waiting["attempts"] == 1
            done = wait_job(api, transient["id"], lambda j: j["status"] == "completed", processes)
            assert (done["attempts"], done["retry_cycle"], done["result"], done["error"]) == (
                2,
                1,
                {"status_code": 200},
                None,
            )
            failed = wait_job(api, exhausted["id"], lambda j: j["status"] == "failed", processes)
            assert failed["attempts"] == 3 and failed["finished_at"] and failed["error"]
            time.sleep(0.3)
            assert request(api, f"/jobs/{failed['id']}")[1] == failed
            status, retried, _ = request(
                api, f"/jobs/{failed['id']}/retry", {"expected_retry_cycle": 1}
            )
            assert status == 200 and retried["retry_cycle"] == 2 and retried["attempts"] == 0
            done = wait_job(api, failed["id"], lambda j: j["status"] == "completed", processes)
            assert (done["attempts"], done["retry_cycle"]) == (1, 2)
            assert (
                request(api, f"/jobs/{failed['id']}/retry", {"expected_retry_cycle": 1})[0] == 409
            )
            assert request(api, "/jobs", dict(WEBHOOK, priority=3), key)[:2] == (200, done)
            done = wait_job(api, email["id"], lambda j: j["status"] == "completed", processes)
            assert done["attempts"] == 1


@pytest.mark.parametrize("drain,expected", [("3", "scheduled"), ("0.1", "processing")])
def test_webhook_drain_preserves_lease_and_never_fabricates_failure_on_cancellation(
    drain, expected
):
    import asyncio

    from queuekit.broker import Broker
    from queuekit.config import Settings

    queue = f"queuekit.webhook-drain.{uuid4().hex}"
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=queue,
        QUEUEKIT_DRAIN_SECONDS=drain,
        QUEUEKIT_LEASE_SECONDS="1.4",
        QUEUEKIT_DB_TIMEOUT=".5",
        QUEUEKIT_HEARTBEAT_SECONDS="0.25",
        QUEUEKIT_LEASE_MARGIN="0.1",
    )
    with running_api(env) as api:
        _, job, _ = request(api, "/jobs", WEBHOOK)

        async def publish():
            async with Broker(Settings(queue=queue)) as broker:
                await broker.publish(job["id"], 1)

        asyncio.run(publish())
        with tempfile.TemporaryFile(mode="w+") as logs:
            worker = subprocess.Popen(
                [sys.executable, "tests/controlled_worker.py", json.dumps([[job["id"], 1, 1]])],
                env=env,
                stdout=logs,
                stderr=logs,
            )
            try:
                wait_job(api, job["id"], lambda j: j["status"] == "processing", (worker,))
                worker.terminate()
                worker.wait(timeout=7)
                assert worker.returncode == 0
                current = request(api, f"/jobs/{job['id']}")[1]
                assert current["status"] == expected and current["attempts"] == 1
                assert current["result"] is current["finished_at"] is None
                if expected == "scheduled":
                    assert current["error"] == {
                        "code": "simulated_failure",
                        "message": "Mock webhook failed.",
                    }
                else:
                    assert current["error"] is None
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait(timeout=3)
                logs.seek(0)
                print(logs.read())

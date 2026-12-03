"""Public HTTP behavior with a separate real API process and real dependencies."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

EMAIL = {
    "type": "email",
    "payload": {"to": "user@example.com", "subject": "Hello", "body": "Welcome"},
}


def request(base, path, body=None, key=None, raw=None):
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Idempotency-Key"] = key
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = Request(base + path, data=data, headers=headers)
    try:
        response = urlopen(req, timeout=8)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, json.load(response), response.headers


@contextmanager
def running_api(env=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile(mode="w+") as logs:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "queuekit.api:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            stdout=logs,
            stderr=logs,
            env=env or os.environ.copy(),
        )
        try:
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                try:
                    if request(base, "/health/live")[0] == 200:
                        break
                except URLError, OSError:
                    pass
                if process.poll() is not None:
                    logs.seek(0)
                    pytest.fail(logs.read())
                time.sleep(0.1)
            else:
                pytest.fail("API startup deadline exceeded")
            yield base
        finally:
            process.terminate()
            try:
                process.wait(timeout=18)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


@pytest.fixture
def api():
    with running_api() as base:
        yield base


def test_submit_and_retrieve_full_job(api):
    status, job, headers = request(api, "/jobs", EMAIL, str(uuid4()))
    assert status == 201
    assert headers["Location"] == f"/jobs/{job['id']}"
    assert request(api, headers["Location"])[:2] == (200, job)
    assert set(job) == {
        "id",
        "type",
        "payload",
        "status",
        "priority",
        "attempts",
        "max_attempts",
        "retry_cycle",
        "progress",
        "result",
        "error",
        "available_at",
        "created_at",
        "started_at",
        "finished_at",
    }
    assert job["payload"] == EMAIL["payload"]
    assert job["status"] == "pending"
    assert job["progress"] is None and job["error"] is None
    assert request(api, "/health/live")[:2] == (200, {"status": "alive"})


def test_email_completes_through_separate_worker_and_publisher(api):
    env = dict(os.environ, QUEUEKIT_QUEUE=f"queuekit.test.{uuid4().hex}")
    with tempfile.TemporaryFile(mode="w+") as logs:
        roles = [
            subprocess.Popen(
                [sys.executable, "-m", f"queuekit.{role}"], env=env, stdout=logs, stderr=logs
            )
            for role in ("worker", "maintenance")
        ]
        try:
            body = dict(EMAIL, priority=3)
            key = str(uuid4())
            status, job, _ = request(api, "/jobs", body, key)
            assert status == 201
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                status, current, _ = request(api, f"/jobs/{job['id']}")
                if current["status"] == "completed":
                    break
                if any(role.poll() is not None for role in roles):
                    logs.seek(0)
                    pytest.fail(logs.read())
                time.sleep(0.15)
            else:
                logs.seek(0)
                pytest.fail(f"Completion deadline exceeded: {current}; {logs.read()}")
            assert current["attempts"] == 1 and current["retry_cycle"] == 1
            assert current["result"]["message_id"].startswith("mock-email-")
            assert current["started_at"] is not None and current["finished_at"] is not None
            assert current["error"] is None and current["progress"] is None
            assert request(api, "/jobs", body, key)[:2] == (200, current)
            changed = dict(body, payload=dict(EMAIL["payload"], subject="Different"))
            assert request(api, "/jobs", changed, key)[0] == 409
        finally:
            for role in roles:
                role.terminate()
            for role in roles:
                try:
                    role.wait(timeout=18)
                except subprocess.TimeoutExpired:
                    role.kill()
                    role.wait(timeout=3)
            logs.seek(0)
            print(logs.read())


@pytest.mark.parametrize(
    "change",
    [
        {"priority": True},
        {"priority": "1"},
        {"priority": 4},
        {"max_attempts": 5},
        {"payload": {"to": "invalid", "subject": "Hello", "body": ""}},
        {"payload": {"to": "user@example.com", "subject": "", "body": ""}},
        {"payload": {"to": "user@example.com", "subject": "Hello", "body": 12}},
        {"payload": {"to": "user@example.com", "subject": "Hello", "body": "", "extra": 1}},
        {"scheduled_at": "2020-01-01T00:00:00"},
        {"scheduled_at": "2020-01-01T00:00:00.1234567Z"},
    ],
)
def test_strict_validation_precedes_existing_key_lookup(api, change):
    key = str(uuid4())
    assert request(api, "/jobs", EMAIL, key)[0] == 201
    status, response, _ = request(api, "/jobs", dict(EMAIL, **change), key)
    assert status == 422
    assert response["error"]["code"] == "validation_error"
    assert response["error"]["details"]["issues"]


def test_invalid_keys_json_uuid_and_missing_jobs(api):
    for key in ("bad key", "x" * 256):
        status, response, _ = request(api, "/jobs", EMAIL, key)
        assert (status, response["error"]["code"]) == (422, "validation_error")
    assert request(api, "/jobs", raw=b"{")[0] == 422
    assert request(api, "/jobs/not-a-uuid")[0] == 422
    status, response, _ = request(api, f"/jobs/{uuid4()}")
    assert (status, response["error"]["code"]) == (404, "job_not_found")


def test_original_schedule_is_normalized_and_retained_for_key_comparison(api):
    key = str(uuid4())
    body = dict(EMAIL, scheduled_at="2020-01-01T02:00:00.123456+02:00")
    status, job, _ = request(api, "/jobs", body, key)
    assert status == 201 and job["status"] == "pending"
    normalized = dict(EMAIL, scheduled_at="2020-01-01T00:00:00.123456Z")
    assert request(api, "/jobs", normalized, key)[:2] == (200, job)
    assert request(api, "/jobs", EMAIL, key)[0] == 409
    key = str(uuid4())
    status, job, _ = request(api, "/jobs", EMAIL, key)
    assert status == 201
    assert request(api, "/jobs", dict(EMAIL, scheduled_at=None), key)[:2] == (200, job)
    future = dict(EMAIL, scheduled_at="2099-01-01T00:00:00Z")
    status, scheduled, _ = request(api, "/jobs", future, str(uuid4()))
    assert status == 201 and scheduled["status"] == "scheduled"
    assert scheduled["attempts"] == 0 and scheduled["started_at"] is None
    webhook = {"type": "webhook", "payload": {"url": "https://example.com", "data": {}}}
    status, job, _ = request(api, "/jobs", webhook)
    assert status == 201 and job["type"] == "webhook"
    for unsupported in (
        {"type": "report", "payload": {"report_type": "sales", "parameters": {}}},
        {"type": "batch", "payload": {"items": [1]}},
    ):
        status, error, _ = request(api, "/jobs", unsupported)
        assert (status, error["error"]["code"]) == (422, "unsupported_job_type")


def test_invalid_json_constants_and_unstorable_strings_are_validation_errors(api):
    for raw in (
        b'{"type":"email","payload":{"to":"user@example.com","subject":"Hi","body":NaN}}',
        b'{"type":"email","payload":{"to":"user@example.com","subject":"Hi","body":"a\\u0000b"}}',
    ):
        status, response, _ = request(api, "/jobs", raw=raw)
        assert (status, response["error"]["code"]) == (422, "validation_error")


def test_worker_renews_during_shutdown_and_leaves_waiting_prompts_unreserved(api):
    import asyncio

    from queuekit.broker import Broker
    from queuekit.config import Settings

    queue = f"queuekit.drain.{uuid4().hex}"
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=queue,
        QUEUEKIT_LEASE_SECONDS="1.4",
        QUEUEKIT_DB_TIMEOUT=".5",
        QUEUEKIT_HEARTBEAT_SECONDS="0.25",
        QUEUEKIT_LEASE_MARGIN="0.1",
        QUEUEKIT_EMAIL_DELAY_MIN="3",
        QUEUEKIT_EMAIL_DELAY_MAX="3",
    )
    first = request(api, "/jobs", EMAIL)[1]
    second = request(api, "/jobs", EMAIL)[1]

    async def publish():
        async with Broker(Settings(queue=queue)) as broker:
            await broker.publish(first["id"], 1)
            await broker.publish(second["id"], 1)

    asyncio.run(publish())
    with tempfile.TemporaryFile(mode="w+") as logs:
        worker = subprocess.Popen(
            [sys.executable, "-m", "queuekit.worker"], env=env, stdout=logs, stderr=logs
        )
        try:
            deadline = time.monotonic() + 10
            while request(api, f"/jobs/{first['id']}")[1]["status"] != "processing":
                assert time.monotonic() < deadline
                time.sleep(0.05)

            async def observe_available_prompt():
                async with Broker(Settings(queue=queue)) as broker:
                    waiting = await broker.receive()
                    assert waiting is not None and waiting.body.decode() == second["id"]
                    # Closing without ack returns it; the worker has no local waiting buffer.

            asyncio.run(observe_available_prompt())
            worker.terminate()
            worker.wait(timeout=8)
            assert worker.returncode == 0
            current = request(api, f"/jobs/{first['id']}")[1]
            assert current["status"] == "completed" and current["attempts"] == 1
            assert request(api, f"/jobs/{second['id']}")[1]["status"] == "pending"
            # The 3-second action outlasts two original lease lengths: drain must renew.
            assert current["result"]["message_id"].startswith("mock-email-")
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=3)
            logs.seek(0)
            print(logs.read())


def test_drain_bound_abandons_processing_without_fabricating_success(api):
    import asyncio

    from queuekit.broker import Broker
    from queuekit.config import Settings

    queue = f"queuekit.abandon.{uuid4().hex}"
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=queue,
        QUEUEKIT_DRAIN_SECONDS="0.1",
        QUEUEKIT_EMAIL_DELAY_MIN="3",
        QUEUEKIT_EMAIL_DELAY_MAX="3",
    )
    job = request(api, "/jobs", EMAIL)[1]

    async def publish():
        async with Broker(Settings(queue=queue)) as broker:
            await broker.publish(job["id"], 1)

    asyncio.run(publish())
    with tempfile.TemporaryFile(mode="w+") as logs:
        worker = subprocess.Popen(
            [sys.executable, "-m", "queuekit.worker"], env=env, stdout=logs, stderr=logs
        )
        try:
            deadline = time.monotonic() + 10
            while request(api, f"/jobs/{job['id']}")[1]["status"] != "processing":
                assert time.monotonic() < deadline
                time.sleep(0.05)
            worker.terminate()
            worker.wait(timeout=4)
            current = request(api, f"/jobs/{job['id']}")[1]
            assert (current["status"], current["attempts"], current["result"]) == (
                "processing",
                1,
                None,
            )
            assert current["finished_at"] is None
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=3)


def test_liveness_and_safe_503_during_database_outage():
    with running_api(dict(os.environ, PGHOST="127.0.0.1", PGPORT="1")) as base:
        assert request(base, "/health/live")[:2] == (200, {"status": "alive"})
        status, response, _ = request(base, "/jobs", EMAIL, str(uuid4()))
        assert (status, response["error"]["code"]) == (503, "service_unavailable")
        assert "may have committed" in response["error"]["message"]
        assert "same Idempotency-Key" in response["error"]["message"]
        status, response, _ = request(base, f"/jobs/{uuid4()}")
        assert (status, response["error"]["code"]) == (503, "service_unavailable")
        status, response, _ = request(base, f"/jobs/{uuid4()}/retry", {"expected_retry_cycle": 1})
        assert (status, response["error"]["code"]) == (503, "service_unavailable")
        assert "same expected_retry_cycle" in response["error"]["message"]
        assert "may have committed" in response["error"]["message"]
        # Malformed input still validates before any persistence attempt.
        assert request(base, "/jobs", dict(EMAIL, priority=True))[0] == 422


def test_concurrent_http_keys_have_one_winner_and_consistent_conflicts(api):
    from concurrent.futures import ThreadPoolExecutor

    key = str(uuid4())
    bodies = [
        dict(EMAIL, payload=dict(EMAIL["payload"], subject=subject))
        for subject in ("A", "B")
        for _ in range(6)
    ]
    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(lambda body: request(api, "/jobs", body, key), bodies))
    created = [job for status, job, _ in results if status == 201]
    assert len(created) == 1
    winner = created[0]
    for body, (status, response, _) in zip(bodies, results, strict=True):
        if body["payload"]["subject"] == winner["payload"]["subject"]:
            assert status in (200, 201) and response["id"] == winner["id"]
        else:
            assert status == 409 and response["error"]["code"] == "idempotency_conflict"


def test_worker_stops_local_completion_when_renewal_cannot_confirm_ownership(api):
    import asyncio

    import psycopg

    from queuekit.broker import Broker
    from queuekit.config import Settings
    from queuekit.persistence import Store

    queue = f"queuekit.lease-loss.{uuid4().hex}"
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=queue,
        QUEUEKIT_LEASE_SECONDS="1.4",
        QUEUEKIT_DB_TIMEOUT=".5",
        QUEUEKIT_HEARTBEAT_SECONDS="0.25",
        QUEUEKIT_LEASE_MARGIN="0.1",
        QUEUEKIT_EMAIL_DELAY_MIN="3",
        QUEUEKIT_EMAIL_DELAY_MAX="3",
    )
    job = request(api, "/jobs", EMAIL)[1]

    async def publish():
        async with Broker(Settings(queue=queue)) as broker:
            await broker.publish(job["id"], 1)

    asyncio.run(publish())
    with tempfile.TemporaryFile(mode="w+") as logs:
        worker = subprocess.Popen(
            [sys.executable, "-m", "queuekit.worker"], env=env, stdout=logs, stderr=logs
        )
        try:
            deadline = time.monotonic() + 10
            while request(api, f"/jobs/{job['id']}")[1]["status"] != "processing":
                assert time.monotonic() < deadline
                time.sleep(0.05)
            # Fault control: prevent renewal until the original authoritative lease expires.
            with psycopg.connect() as controller:
                controller.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job["id"],))
                time.sleep(1.6)
            time.sleep(1.6)  # Beyond the mock action's 3-second duration.
            current = request(api, f"/jobs/{job['id']}")[1]
            assert (current["status"], current["result"], current["finished_at"]) == (
                "processing",
                None,
                None,
            )
            assert worker.poll() is None  # Abandon the attempt, keep the worker process alive.

            async def verify():
                store = Store()
                attempts = (await store.inspect(job["id"]))["attempts"]
                assert len(attempts) == 1 and attempts[0]["outcome"] is None
                assert (
                    await store.reconcile_claim(job["id"], attempts[0]["ownership_token"])
                ).kind == "expired"

            asyncio.run(verify())
        finally:
            worker.terminate()
            try:
                worker.wait(timeout=5)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=3)
            logs.seek(0)
            print(logs.read())


def test_retry_requires_strict_cycle_and_reports_missing_or_ineligible_job(api):
    _, job, _ = request(api, "/jobs", EMAIL)
    route = f"/jobs/{job['id']}/retry"
    for body in (
        {},
        {"expected_retry_cycle": True},
        {"expected_retry_cycle": "1"},
        {"expected_retry_cycle": 0},
        {"expected_retry_cycle": 1, "extra": 1},
    ):
        status, response, _ = request(api, route, body)
        assert (status, response["error"]["code"]) == (422, "validation_error")
    status, response, _ = request(api, route, {"expected_retry_cycle": 1})
    assert (status, response["error"]["code"]) == (409, "retry_conflict")
    assert response["error"]["details"] == {"current_status": "pending", "current_retry_cycle": 1}
    status, response, _ = request(api, f"/jobs/{uuid4()}/retry", {"expected_retry_cycle": 1})
    assert (status, response["error"]["code"]) == (404, "job_not_found")
    assert request(api, "/jobs/not-a-uuid/retry", {"expected_retry_cycle": 1})[0] == 422

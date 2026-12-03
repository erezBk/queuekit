"""Compose recovery continues during broker interruption, then publishes after restore."""

import tempfile
import time
from pathlib import Path


def run(compose, http):
    compose("stop", "-t", "20", "worker")
    body = {
        "type": "email",
        "payload": {
            "to": "user@example.com",
            "subject": "Broker-independent recovery",
            "body": "",
        },
    }
    _, active, _ = http("/jobs", body)
    with tempfile.TemporaryDirectory(prefix="queuekit-broker-gate-") as directory:
        override = Path(directory, "gate.yml")
        override.write_text(
            "services:\n  worker:\n    command: [python, tests/file_gated_worker.py]\n"
        )
        compose("-f", str(override), "up", "-d", "--force-recreate", "worker")
        deadline = time.monotonic() + 20
        while http(f"/jobs/{active['id']}")[1]["status"] != "processing":
            assert time.monotonic() < deadline
            time.sleep(0.1)
        compose("stop", "-t", "10", "rabbitmq")
        compose("stop", "-t", "10", "maintenance")
        compose("up", "-d", "--wait", "maintenance")
        assert not compose("ps", "--status", "running", "-q", "rabbitmq", capture=True)
        assert (
            compose("exec", "-T", "worker", "cat", "/tmp/queuekit-action-started", capture=True)
            == active["id"]
        )
        compose("exec", "-T", "worker", "touch", "/tmp/queuekit-action-release")
        deadline = time.monotonic() + 15
        while http(f"/jobs/{active['id']}")[1]["status"] != "completed":
            assert time.monotonic() < deadline
            time.sleep(0.1)
        assert http(f"/jobs/{active['id']}")[1]["attempts"] == 1
        compose("stop", "-t", "20", "worker")
    print("PASS valid active action completes while broker is stopped", flush=True)
    _, job, _ = http("/jobs", body)
    # Test-only committed-claim control, followed by process exit without an action.
    # Actual abrupt process death is separately exercised by test_recovery_process.py.
    compose(
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "app",
        "python",
        "-c",
        f"""
import asyncio
from uuid import uuid4
from queuekit.config import Settings
from queuekit.persistence import Store
async def main():
    store = Store(Settings(lease_seconds=2, heartbeat_seconds=.2, db_timeout=.5, lease_margin=.1))
    worker, token = uuid4(), uuid4()
    await store.register_worker(worker)
    assert (await store.claim('{job["id"]}', worker, token)).kind == 'owned'
asyncio.run(main())
""",
    )
    deadline = time.monotonic() + 20
    while True:
        current = http(f"/jobs/{job['id']}")[1]
        if current["status"] == "pending" and current["attempts"] == 1:
            break
        assert time.monotonic() < deadline, current
        time.sleep(0.1)
    assert current["error"]["code"] == "lease_expired"
    compose("up", "-d", "--wait", "--wait-timeout", "180", "rabbitmq")
    compose("up", "-d", "--wait", "worker")
    deadline = time.monotonic() + 30
    while True:
        current = http(f"/jobs/{job['id']}")[1]
        if current["status"] == "completed":
            break
        assert time.monotonic() < deadline, current
        time.sleep(0.1)
    assert current["attempts"] == 2
    print(
        "PASS DB-only recovery/scheduling during broker interruption and restored completion",
        flush=True,
    )

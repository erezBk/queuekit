"""Compose timeout/retry journey using the existing test-only file action gate."""

import tempfile
import time
from pathlib import Path


def run(compose, http):
    compose("stop", "-t", "20", "worker", "maintenance")
    body = {
        "type": "email",
        "payload": {"to": "user@example.com", "subject": "Runtime timeout", "body": ""},
    }
    _, job, _ = http("/jobs", body)
    with tempfile.TemporaryDirectory(prefix="queuekit-timeout-demo-") as directory:
        override = Path(directory, "timeout.yml")
        override.write_text(
            "services:\n  worker:\n    command: [python, tests/file_gated_worker.py]\n"
            "    environment:\n      QUEUEKIT_JOB_TIMEOUT_SECONDS: '4'\n"
            "      QUEUEKIT_LEASE_SECONDS: '3'\n      QUEUEKIT_HEARTBEAT_SECONDS: '.3'\n"
            "      QUEUEKIT_DB_TIMEOUT: '.5'\n      QUEUEKIT_LEASE_MARGIN: '.2'\n"
            "      QUEUEKIT_RETRY_INTERVAL: '.1'\n"
        )
        compose("-f", str(override), "up", "-d", "--force-recreate", "worker")
        # Maintenance is stopped: publish one real prompt explicitly so the timed
        # failure remains observable before scheduler promotion/republication.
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
from queuekit.broker import Broker
async def main():
    async with Broker() as broker:
        await broker.publish('{job["id"]}', 1)
asyncio.run(main())
""",
        )
        deadline = time.monotonic() + 20
        while True:
            current = http(f"/jobs/{job['id']}")[1]
            if current["status"] == "scheduled":
                break
            assert time.monotonic() < deadline, current
            time.sleep(0.1)
        assert current["attempts"] == 1
        assert current["error"]["code"] == "execution_timeout"
        assert (
            compose("exec", "-T", "worker", "cat", "/tmp/queuekit-action-started", capture=True)
            == job["id"]
        )
        compose("exec", "-T", "worker", "touch", "/tmp/queuekit-action-release")
        compose("up", "-d", "--wait", "maintenance")
        deadline = time.monotonic() + 30
        while True:
            done = http(f"/jobs/{job['id']}")[1]
            if done["status"] == "completed":
                break
            assert time.monotonic() < deadline, done
            time.sleep(0.1)
        assert done["attempts"] == 2 and done["error"] is None
    compose("stop", "-t", "20", "worker")
    compose("up", "-d", "--wait", "worker")
    print(
        "PASS composed renewable action timeout, preserved attempt and successful retry", flush=True
    )

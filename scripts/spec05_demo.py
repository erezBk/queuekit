"""Reproducible Compose report and interrupted batch demonstration."""

import json
import tempfile
import time
from pathlib import Path


def run(compose, http):
    def wait_job(job_id, state, seconds=35):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            current = http(f"/jobs/{job_id}")[1]
            if current["status"] == state:
                return current
            time.sleep(0.1)
        raise AssertionError(f"Timed out waiting for {state}: {current}")

    report = {"type": "report", "payload": {"report_type": "sales", "parameters": {}}}
    code, job, _ = http("/jobs", report, "spec05-report")
    assert code == 201
    done = wait_job(job["id"], "completed")
    assert done["progress"] is None and set(done["result"]) == {"file_url"}
    assert done["result"]["file_url"].startswith("https://example.com/mock-reports/")
    assert http("/jobs", report, "spec05-report")[:2] == (200, done)
    print(f"PASS mock report reference (no file generated): {done['result']}", flush=True)

    compose("stop", "-t", "20", "worker")
    body = {"type": "batch", "payload": {"items": ["A", "B", "C"]}}
    _, job, _ = http("/jobs", body, "spec05-batch")
    with tempfile.TemporaryDirectory(prefix="queuekit-batch-gates-") as directory:
        override = Path(directory, "gate.yml")
        override.write_text(
            "services:\n  worker:\n    command: [python, tests/file_batch_worker.py]\n"
            "    environment:\n      QUEUEKIT_LEASE_SECONDS: '6'\n"
            "      QUEUEKIT_HEARTBEAT_SECONDS: '1'\n      QUEUEKIT_DB_TIMEOUT: '1'\n"
            "      QUEUEKIT_LEASE_MARGIN: '.2'\n      QUEUEKIT_RETRY_INTERVAL: '.1'\n"
        )

        def event(index, phase, attempt):
            deadline = time.monotonic() + 25
            expected = {
                "job_id": job["id"],
                "cycle": 1,
                "attempt": attempt,
                "index": index,
                "phase": phase,
            }
            while time.monotonic() < deadline:
                raw = compose(
                    "exec",
                    "-T",
                    "worker",
                    "python",
                    "-c",
                    "from pathlib import Path; p=Path('/tmp/queuekit-batch-event'); "
                    "print(p.read_text() if p.exists() else '{}')",
                    capture=True,
                )
                if json.loads(raw) == expected:
                    return
                time.sleep(0.1)
            raise AssertionError(f"Missing item gate {expected}")

        def release(index, phase, attempt):
            event(index, phase, attempt)
            compose(
                "exec",
                "-T",
                "worker",
                "touch",
                f"/tmp/queuekit-release-1-{attempt}-{index}-{phase}",
            )

        compose("-f", str(override), "up", "-d", "--force-recreate", "worker")
        for phase in ("before_action", "after_action"):
            release(0, phase, 1)
        event(0, "after_checkpoint", 1)
        partial = http(f"/jobs/{job['id']}")[1]
        assert partial["progress"] == {"completed_items": 1, "total_items": 3, "percent": 33.33}
        assert any(j == partial for j in http("/jobs?type=batch")[1]["items"])
        print(f"PASS durable HTTP/list progress before death: {partial['progress']}", flush=True)
        compose("kill", "-s", "SIGKILL", "worker")
        wait_job(job["id"], "pending")
        compose("-f", str(override), "up", "-d", "--force-recreate", "worker")
        event(1, "before_action", 2)
        print("PASS replacement attempt begins at index 1 (B), skipping committed A", flush=True)
        for index in (1, 2):
            for phase in ("before_action", "after_action", "after_checkpoint"):
                release(index, phase, 2)
        done = wait_job(job["id"], "completed")
        assert done["attempts"] == 2 and done["result"] == {"total_items": 3, "processed_items": 3}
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
from queuekit.persistence import Store
async def main():
    attempts = (await Store().inspect('{job["id"]}'))['attempts']
    assert [a['outcome'] for a in attempts] == ['lease_expired', 'completed']
    assert [a['attempt_number'] for a in attempts] == [1, 2]
    print('PASS Store history:', [(a['attempt_number'], a['outcome']) for a in attempts])
asyncio.run(main())
""",
        )
        compose("stop", "-t", "20", "worker")
    compose("up", "-d", "--force-recreate", "worker")
    print("PASS composed batch death, recovery, resume and completion", flush=True)

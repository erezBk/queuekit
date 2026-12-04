"""Additional disposable Compose journeys; only webhook outcomes are controlled."""

import json
import subprocess
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta


def run(compose, http):
    def wait(job_id, predicate, seconds=45):
        until = time.monotonic() + seconds
        current = None
        while time.monotonic() < until:
            status, current, _ = http(f"/jobs/{job_id}")
            assert status == 200
            if predicate(current):
                return current
            time.sleep(0.1)
        raise AssertionError(f"Spec 02 state deadline exceeded: {current}")

    compose("stop", "-t", "20", "worker")
    email_body = {
        "type": "email",
        "payload": {"to": "user@example.com", "subject": "Future", "body": ""},
        "scheduled_at": (datetime.now(UTC) + timedelta(seconds=5)).isoformat(),
    }
    webhook_body = {"type": "webhook", "payload": {"url": "https://example.com/hook", "data": {}}}
    _, email, _ = http("/jobs", email_body, "spec02-future")
    assert email["status"] == "scheduled" and email["attempts"] == 0
    _, transient, _ = http("/jobs", webhook_body, "spec02-transient")
    _, exhausted, _ = http("/jobs", webhook_body, "spec02-exhausted")
    failures = [[transient["id"], 1, 1]] + [[exhausted["id"], 1, n] for n in (1, 2, 3)]
    with controlled_worker(compose, failures):
        waiting = wait(transient["id"], lambda j: j["status"] == "scheduled")
        assert waiting["error"] == {"code": "simulated_failure", "message": "Mock webhook failed."}
        completed = wait(transient["id"], lambda j: j["status"] == "completed")
        assert (
            completed["attempts"],
            completed["retry_cycle"],
            completed["result"],
            completed["error"],
        ) == (
            2,
            1,
            {"status_code": 200},
            None,
        )
        failed = wait(exhausted["id"], lambda j: j["status"] == "failed")
        assert failed["attempts"] == 3 and failed["finished_at"] and failed["error"]
        time.sleep(0.3)
        assert http(f"/jobs/{failed['id']}")[1] == failed
        completed = wait(email["id"], lambda j: j["status"] == "completed")
        assert completed["attempts"] == 1
        assert http("/jobs", email_body, "spec02-future")[:2] == (200, completed)
        print(
            "PASS scheduled email, injected fail-once success and three-claim exhaustion (base 1s)",
            flush=True,
        )

        compose("stop", "-t", "10", "rabbitmq")
        scheduled_body = dict(
            email_body, scheduled_at=(datetime.now(UTC) + timedelta(seconds=3)).isoformat()
        )
        _, future, _ = http("/jobs", scheduled_body)
        assert future["status"] == "scheduled"
        # Restart while broker remains stopped: scheduling cannot await broker connection.
        compose("restart", "maintenance")
        pending = wait(future["id"], lambda j: j["status"] == "pending")
        assert pending["attempts"] == 0 and pending["started_at"] is None
        status, retried, _ = http(f"/jobs/{failed['id']}/retry", {"expected_retry_cycle": 1})
        assert status == 200 and retried["retry_cycle"] == 2 and retried["attempts"] == 0
        time.sleep(0.3)
        assert http(f"/jobs/{failed['id']}")[1]["status"] == "pending"
        compose("up", "-d", "--wait", "--wait-timeout", "180", "rabbitmq")
        completed = wait(failed["id"], lambda j: j["status"] == "completed")
        assert (completed["attempts"], completed["retry_cycle"], completed["result"]) == (
            1,
            2,
            {"status_code": 200},
        )
        status, conflict, _ = http(f"/jobs/{failed['id']}/retry", {"expected_retry_cycle": 1})
        assert status == 409 and conflict["error"]["code"] == "retry_conflict"
        assert http("/jobs", webhook_body, "spec02-exhausted")[:2] == (200, completed)
        wait(future["id"], lambda j: j["status"] == "completed")
        print(
            "PASS broker-down scheduler restart/promotion and manual retry; "
            "restored delivery and stale conflict",
            flush=True,
        )


@contextmanager
def controlled_worker(compose, failures):
    container = compose(
        "run",
        "-d",
        "--no-deps",
        "app",
        "python",
        "tests/controlled_worker.py",
        json.dumps(failures),
        capture=True,
    )
    try:
        yield
    finally:
        # Compose down excludes detached one-off run containers. Remove only this
        # exact owned ID before project network/image cleanup, even on test failure.
        try:
            subprocess.run(["docker", "stop", "-t", "20", container], check=True, timeout=35)
        finally:
            subprocess.run(["docker", "rm", "-f", container], check=True, timeout=20)

"""Health modes, staleness, retained-volume restart and real JSON role events."""

import json
import tempfile
import time
from pathlib import Path


def run(compose, http, refresh_api):
    def health(state, fresh=None, seconds=20):
        until = time.monotonic() + seconds
        while True:
            code, value, _ = http("/health")
            assert code == 200, value
            if value["status"] == state and (fresh is None or value["workers"]["fresh"] == fresh):
                return value
            assert time.monotonic() < until, value
            time.sleep(0.1)

    health("healthy")
    compose("stop", "-t", "20", "worker")
    health("degraded", {"idle": 0, "busy": 0, "draining": 0})
    body = {"type": "email", "payload": {"to": "user@example.com", "subject": "ops", "body": ""}}
    _, job, _ = http("/jobs", body, "spec06-retained")
    with tempfile.TemporaryDirectory(prefix="queuekit-presence-") as temporary:
        override = Path(temporary, "worker.yml")
        override.write_text(
            "services:\n  worker:\n    command: [python, tests/file_gated_worker.py]\n"
        )
        compose("-f", str(override), "up", "-d", "--force-recreate", "worker")
        health("healthy", {"idle": 0, "busy": 1, "draining": 0})
        # SIGTERM observes draining while the held action is still supervised.
        compose("kill", "-s", "SIGTERM", "worker")
        health("degraded", {"idle": 0, "busy": 0, "draining": 1})
        compose("exec", "-T", "worker", "touch", "/tmp/queuekit-action-release")
        until = time.monotonic() + 20
        while http(f"/jobs/{job['id']}")[1]["status"] != "completed":
            assert time.monotonic() < until
            time.sleep(0.1)
    compose("up", "-d", "--wait", "--force-recreate", "worker")
    health("healthy")
    compose("kill", "-s", "SIGKILL", "worker")
    health("degraded", {"idle": 0, "busy": 0, "draining": 0})
    compose("up", "-d", "--wait", "worker")
    health("healthy", {"idle": 1, "busy": 0, "draining": 0})
    print("PASS idle/busy/draining/stale presence and replacement capacity", flush=True)

    # Recreating workers intentionally discards prior container logs. Exercise
    # this current production entry point before inspecting its current output.
    code, logged_job, _ = http("/jobs", body, "spec06-production-log")
    assert code == 201
    until = time.monotonic() + 15
    while http(f"/jobs/{logged_job['id']}")[1]["status"] != "completed":
        assert time.monotonic() < until
        time.sleep(0.1)

    for role in ("api", "worker", "maintenance"):
        output = compose("logs", "--no-log-prefix", "--no-color", role, capture=True)
        events = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
        assert events and all(e["role"] == role and e["timestamp"].endswith("Z") for e in events)
        expected = {
            "api": {"job_submitted"},
            "worker": {"claimed", "outcome_recorded"},
            "maintenance": {"published"},
        }[role]
        assert expected <= {e["event"] for e in events}, (role, events)
        for event in events:
            if event["event"] in expected:
                assert event["job_id"]
                if role == "worker":
                    assert event["worker_id"] and event["attempt_token"]

    print("PASS contextual JSON application events across all roles", flush=True)

    before = http(f"/jobs/{job['id']}")[1]
    # Keep both volumes; restart every runtime role/dependency and rediscover the host port.
    compose("stop", "-t", "20", "api", "worker", "maintenance")
    compose("restart", "postgres", "rabbitmq")
    compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres", "rabbitmq")
    compose("up", "-d", "--wait", "--wait-timeout", "180", "api", "worker", "maintenance")
    refresh_api()
    health("healthy")
    assert http(f"/jobs/{job['id']}")[1] == before
    assert http("/jobs", body, "spec06-retained")[:2] == (200, before)
    print("PASS retained-volume restart preserves results and idempotency binding", flush=True)

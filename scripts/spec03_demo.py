"""Disposable Compose inspection/cancellation journey, supplementing controlled priority tests."""

import time


def run(compose, http):
    def wait(job_id):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status, current, _ = http(f"/jobs/{job_id}")
            assert status == 200
            if current["status"] == "completed":
                return current
            time.sleep(0.1)
        raise AssertionError(f"Completion deadline: {current}")

    compose("stop", "-t", "20", "worker")
    body = {
        "type": "email",
        "payload": {"to": "user@example.com", "subject": "Controls", "body": ""},
    }
    _, pending, _ = http("/jobs", body, "spec03-cancel-pending")
    future_body = dict(body, scheduled_at="2099-01-01T00:00:00Z")
    _, future, _ = http("/jobs", future_body)
    live = [http("/jobs", dict(body, priority=p))[1] for p in (1, 3, 2)]
    page = http("/jobs?status=pending&type=email&limit=2")[1]
    assert len(page["items"]) == 2 and page["next_offset"] == 2
    assert all(j["status"] == "pending" and j["type"] == "email" for j in page["items"])
    assert http("/jobs?status=pending&type=email&limit=2&offset=2")[1]["items"]
    cancelled = []
    for original in (pending, future):
        route = f"/jobs/{original['id']}/cancel"
        status, current, _ = http(route, raw=b"")
        assert status == 200 and current["status"] == "cancelled" and current["attempts"] == 0
        assert http(route, raw=b"")[:2] == (200, current)
        cancelled.append(current)
    assert http("/jobs", body, "spec03-cancel-pending")[:2] == (200, cancelled[0])
    # Wait until publisher has confirmed the cancelled pending job's retained intent.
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
    async with asyncio.timeout(15):
        while True:
            rows = (await Store().inspect('{pending["id"]}'))['intents']
            if rows and all(row['published_at'] for row in rows):
                break
            await asyncio.sleep(.1)
asyncio.run(main())
""",
    )
    compose("up", "-d", "--wait", "worker")
    for job in live:
        done = wait(job["id"])
        assert done["attempts"] == 1
    for job in cancelled:
        assert http(f"/jobs/{job['id']}")[:2] == (200, job)
    assert http(f"/jobs/{live[0]['id']}/cancel", raw=b"")[0] == 409
    print(
        "PASS composed filtered pages, pending/scheduled cancel, repeat/key replay, "
        "stale prompts and completed conflict",
        flush=True,
    )

    compose("stop", "-t", "20", "worker")
    compose("stop", "-t", "10", "rabbitmq")
    _, pending, _ = http("/jobs", body)
    _, future, _ = http("/jobs", future_body)
    for job in (pending, future):
        status, current, _ = http(f"/jobs/{job['id']}/cancel", raw=b"")
        assert status == 200 and current["status"] == "cancelled" and current["attempts"] == 0
    compose("up", "-d", "--wait", "--wait-timeout", "180", "rabbitmq")
    compose("up", "-d", "--wait", "worker")
    print(
        "PASS DB-only cancellation while RabbitMQ is stopped; restored owned services", flush=True
    )

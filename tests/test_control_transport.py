"""Fresh selectable priority, stale cancellation prompts and causal single-worker capacity."""

import asyncio
import os
import socket
import subprocess
import sys
import tempfile
from uuid import uuid4

from test_http import EMAIL, request, running_api
from test_schedule_http import wait_job

from queuekit.broker import Broker
from queuekit.config import Settings


def test_fresh_confirmed_queue_selects_all_high_priorities_first():
    async def scenario():
        settings = Settings(queue=f"queuekit.fresh-priority.{uuid4().hex}")
        try:
            async with Broker(settings) as broker:
                published = [(uuid4(), p) for p in (1, 2, 1, 3, 2, 3, 1, 3, 2)]
                for job_id, priority in published:
                    await broker.publish(job_id, priority)
                priorities = {str(job_id): p for job_id, p in published}
                selected = []
                for _ in published:
                    message = await broker.receive()
                    assert message is not None and not message.redelivered
                    selected.append(priorities[message.body.decode()])
                    assert await broker.acknowledge(message)
                assert selected == [3, 3, 3, 2, 2, 2, 1, 1, 1]
                assert await broker.receive() is None
        finally:
            async with Broker(settings) as broker:
                await broker.queue.delete(if_unused=False, if_empty=False)

    asyncio.run(scenario())


def test_one_busy_worker_leaves_backlog_selectable_and_retires_cancelled_prompts(isolated_database):
    settings = Settings(queue=f"queuekit.capacity.{uuid4().hex}")
    env = dict(os.environ, QUEUEKIT_QUEUE=settings.queue)

    async def publish(jobs):
        async with Broker(settings) as broker:
            for job in jobs:
                await broker.publish(job["id"], job["priority"])

    def send(jobs):
        asyncio.run(publish(jobs))

    async def ready_count():
        async with Broker(settings) as broker:
            result = await broker.channel.declare_queue(settings.queue, passive=True)
            return result.declaration_result.message_count

    worker = None
    try:
        with (
            running_api(env) as api,
            socket.socket() as gate,
            tempfile.TemporaryFile(mode="w+") as logs,
        ):
            gate.bind(("127.0.0.1", 0))
            gate.listen()
            gate.settimeout(12)
            _, cancelled, _ = request(api, "/jobs", dict(EMAIL, priority=3))
            send([cancelled])  # Prompt confirmed before cancellation.
            cancelled = request(api, f"/jobs/{cancelled['id']}/cancel", raw=b"")[1]
            send([cancelled])  # Racing/late publication is also harmless.
            _, a, _ = request(api, "/jobs", EMAIL)
            send([a])
            worker = subprocess.Popen(
                [sys.executable, "tests/gated_worker.py", str(gate.getsockname()[1])],
                env=env,
                stdout=logs,
                stderr=logs,
            )
            try:
                with gate.accept()[0] as action:
                    action.settimeout(8)
                    assert action.recv(128).decode().strip() == a["id"]
                    assert request(api, f"/jobs/{a['id']}")[1]["status"] == "processing"
                    assert request(api, f"/jobs/{a['id']}/cancel", raw=b"")[0] == 409
                    assert request(api, f"/jobs/{cancelled['id']}")[1] == cancelled
                    _, b, _ = request(api, "/jobs", EMAIL)
                    _, c, _ = request(api, "/jobs", dict(EMAIL, priority=3))
                    send([b, c])  # Both confirms precede release; no worker private backlog.
                    assert asyncio.run(ready_count()) == 2
                    for job in (b, c):
                        assert request(api, f"/jobs/{job['id']}")[1]["status"] == "pending"
                    assert request(api, f"/jobs/{a['id']}")[1]["status"] == "processing"
                    action.sendall(b"release\n")
                with gate.accept()[0] as action:
                    action.settimeout(8)
                    assert action.recv(128).decode().strip() == c["id"]
                    assert request(api, f"/jobs/{a['id']}")[1]["status"] == "completed"
                    assert request(api, f"/jobs/{b['id']}")[1]["status"] == "pending"
                    assert asyncio.run(ready_count()) == 1
                    action.sendall(b"release\n")
                with gate.accept()[0] as action:
                    action.settimeout(8)
                    assert action.recv(128).decode().strip() == b["id"]
                    assert request(api, f"/jobs/{c['id']}")[1]["status"] == "completed"
                    action.sendall(b"release\n")
                wait_job(api, b["id"], lambda j: j["status"] == "completed", (worker,))
                assert asyncio.run(ready_count()) == 0
                assert request(api, f"/jobs/{cancelled['id']}")[1] == cancelled
                from queuekit.persistence import Store

                snapshot = asyncio.run(Store().inspect(cancelled["id"]))
                assert snapshot["attempts"] == []
            finally:
                worker.terminate()
                try:
                    worker.wait(timeout=18)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=3)
                logs.seek(0)
                print(logs.read())
    finally:

        async def cleanup():
            async with Broker(settings) as broker:
                await broker.queue.delete(if_unused=False, if_empty=False)

        asyncio.run(cleanup())

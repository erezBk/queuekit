"""Read-only diagnostics isolated from driver cancellation in a disposable process.

Each API process shares at most one collection. There is no historical cache.
The response deadline is five seconds; OS termination/reaping retains the slot,
so slow client cleanup cannot accumulate connections or probe tasks.
"""

import asyncio
import copy
import json
import logging
import os
import sys
from datetime import UTC, datetime

import aio_pika
import psycopg
from aio_pika.exceptions import AMQPException, ChannelNotFoundEntity

from queuekit.config import Settings
from queuekit.persistence import Store

DEADLINE = 5
log = logging.getLogger(__name__)


def empty(reason="probe_timeout"):
    return {
        "dependencies": {
            name: {"status": "unknown", "reason": reason} for name in ("database", "broker")
        },
        "workers": {"fresh": None, "reason": reason},
        "jobs": {"counts": None, "reason": reason},
        "queue": {"ready_messages": None, "reason": reason},
        "outbox": {"outstanding_intents": None, "reason": reason},
    }


def response(observations):
    data = copy.deepcopy(observations)
    reasons = [
        f"{name}_unavailable"
        for name, value in data["dependencies"].items()
        if value["status"] != "up"
    ]
    unavailable = bool(reasons)
    if data["workers"]["fresh"] is None:
        reasons.append("workers_unavailable")
    elif not (data["workers"]["fresh"]["idle"] + data["workers"]["fresh"]["busy"]):
        reasons.append("no_active_workers")
    for section, field, reason in (
        ("jobs", "counts", "job_counts_unavailable"),
        ("queue", "ready_messages", "queue_depth_unavailable"),
        ("outbox", "outstanding_intents", "outbox_count_unavailable"),
    ):
        if data[section][field] is None:
            reasons.append(reason)
    return dict(
        status="unavailable" if unavailable else "degraded" if reasons else "healthy",
        checked_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        reasons=reasons,
        **data,
    )


class Health:
    def __init__(self):
        self.task = None
        self.data = empty()
        self.deadline = 0

    async def get(self):
        loop = asyncio.get_running_loop()
        if self.task is None or self.task.done():
            if self.task is not None:
                self.task.result()  # Supervision: never silently discard a task failure.
            self.data = empty()
            self.deadline = loop.time() + DEADLINE
            self.task = asyncio.create_task(self.collect(self.data, self.deadline))
        task, data, deadline = self.task, self.data, self.deadline
        remaining = deadline - loop.time()
        if remaining <= 0:
            return response(empty("probe_cleanup"))
        await asyncio.wait((task,), timeout=remaining)
        return response(data)

    async def collect(self, data, deadline):
        process = None
        try:
            async with asyncio.timeout_at(deadline):
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "queuekit.health",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                while line := await process.stdout.readline():
                    section, value = json.loads(line)
                    if section in ("database", "broker"):
                        data["dependencies"][section] = value
                    else:
                        data[section] = value
                if await process.wait() != 0:
                    self.failed_sections(data)
        except TimeoutError:
            log.warning("health_probe_incomplete")
        except OSError, ValueError:
            self.failed_sections(data)
            log.warning("health_probe_failed")
        finally:
            if process is not None:
                if process.returncode is None:
                    process.kill()
                # No driver cancellation here: kernel kill closes all probe sockets.
                # Keep the single slot occupied until reaping finishes.
                await process.wait()

    @staticmethod
    def failed_sections(data):
        for value in (
            *data["dependencies"].values(),
            *(data[key] for key in ("workers", "jobs", "queue", "outbox")),
        ):
            if value["reason"] == "probe_timeout":
                value["reason"] = "probe_failed"

    async def close(self):
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)


emitted = set()


def emit(section, value):
    emitted.add(section)
    print(json.dumps((section, value)), flush=True)


def failure(exc):
    if "timeout" in str(exc).lower() or isinstance(
        exc, (TimeoutError, psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable)
    ):
        return "probe_timeout"
    return "probe_failed"


async def database(settings):
    store = Store(settings)
    try:
        await store.database_probe()
    except (psycopg.Error, TimeoutError, OSError) as exc:
        emit(
            "database",
            {
                "status": "unknown" if failure(exc) == "probe_timeout" else "down",
                "reason": failure(exc),
            },
        )
        for section, field in (
            ("workers", "fresh"),
            ("jobs", "counts"),
            ("outbox", "outstanding_intents"),
        ):
            emit(section, {field: None, "reason": "database_unavailable"})
        return
    emit("database", {"status": "up", "reason": None})

    async def count(section, field, operation):
        try:
            value = {field: await operation(), "reason": None}
        except (psycopg.Error, TimeoutError, OSError) as exc:
            value = {field: None, "reason": failure(exc)}
        emit(section, value)

    await asyncio.gather(
        count("workers", "fresh", store.worker_counts),
        count("jobs", "counts", store.job_counts),
        count("outbox", "outstanding_intents", store.outbox_count),
    )


async def broker_diagnostics(settings):
    connection = None
    connected = False
    try:
        async with asyncio.timeout(2):
            connection = await aio_pika.connect(
                host=settings.broker_host,
                login=os.getenv("RABBITMQ_USER", "queuekit"),
                password=os.getenv("RABBITMQ_PASSWORD", "queuekit_local_broker"),
                timeout=2,
            )
            connected = True
            emit("broker", {"status": "up", "reason": None})
            channel = await connection.channel(publisher_confirms=False)
            queue = await channel.declare_queue(settings.queue, passive=True, timeout=1)
            emit(
                "queue", {"ready_messages": queue.declaration_result.message_count, "reason": None}
            )
    except (AMQPException, OSError, TimeoutError) as exc:
        if not connected:
            emit(
                "broker",
                {
                    "status": "unknown" if isinstance(exc, TimeoutError) else "down",
                    "reason": failure(exc),
                },
            )
        emit(
            "queue",
            {
                "ready_messages": None,
                "reason": "queue_missing"
                if isinstance(exc, ChannelNotFoundEntity)
                else failure(exc),
            },
        )
    finally:
        if connection is not None:
            async with asyncio.timeout(1):
                await connection.close()


async def collect():
    settings = Settings.from_env()
    results = await asyncio.gather(
        database(settings), broker_diagnostics(settings), return_exceptions=True
    )
    if any(isinstance(result, Exception) for result in results):
        defaults = empty("probe_failed")
        dependencies = defaults.pop("dependencies")
        for section, value in (dependencies | defaults).items():
            if section not in emitted:
                emit(section, value)


if __name__ == "__main__":
    asyncio.run(collect())

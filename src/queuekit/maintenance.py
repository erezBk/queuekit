"""Independent supervised due scheduler and outbox publisher."""

import asyncio
import logging

import psycopg
from aio_pika.exceptions import AMQPException, ChannelInvalidStateError

from queuekit.broker import Broker
from queuekit.persistence import Store
from queuekit.runtime import pause, run_role

log = logging.getLogger("queuekit.maintenance")


async def publish(settings, stop):
    store = Store(settings)
    while not stop.is_set():
        try:
            async with Broker(settings) as broker:
                log.info("publisher_connected")
                while not stop.is_set():
                    intents = await store.pending_intents()
                    for intent in intents:
                        if stop.is_set():
                            break
                        await broker.publish(intent["job_id"], intent["priority"])
                        await store.mark_published(intent["id"])
                        log.info(
                            "published",
                            extra={"job_id": intent["job_id"], "intent_id": intent["id"]},
                        )
                    if not intents:
                        await pause(stop, settings.retry_interval)
        except (
            psycopg.Error,
            TimeoutError,
            OSError,
            AMQPException,
            ChannelInvalidStateError,
        ) as exc:
            log.warning("publisher_retry", extra={"error_type": type(exc).__name__})
            await pause(stop, settings.retry_interval)


async def schedule(settings, stop):
    store = Store(settings)
    while not stop.is_set():
        try:
            count = await store.promote_due()
            if count:
                log.info("scheduled_promoted", extra={"count": count})
        except (psycopg.Error, TimeoutError, OSError) as exc:
            log.warning("scheduler_retry", extra={"error_type": type(exc).__name__})
        await pause(stop, settings.scheduler_interval)


async def recover(settings, stop):
    store = Store(settings)
    while not stop.is_set():
        try:
            for candidate in await store.expired_claims():
                if stop.is_set():
                    break
                if await store.recover(candidate["id"], candidate["ownership_token"]):
                    log.info(
                        "lease_recovered",
                        extra={
                            "job_id": candidate["id"],
                            "attempt_token": candidate["ownership_token"],
                        },
                    )
        except (psycopg.Error, TimeoutError, OSError) as exc:
            # An uncertain transition can be rescanned: its observed token and
            # unresolved history are rechecked under the job lock on every write.
            log.warning("recovery_retry", extra={"error_type": type(exc).__name__})
        await pause(stop, settings.recovery_interval)


async def maintain(settings, stop):
    tasks = [asyncio.create_task(role(settings, stop)) for role in (publish, schedule, recover)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            await task
        if not stop.is_set():
            raise RuntimeError("Maintenance task exited unexpectedly")
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    run_role(maintain, drain=5)

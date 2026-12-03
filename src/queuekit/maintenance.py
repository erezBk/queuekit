"""Single outbox publisher. Other maintenance responsibilities arrive in later specs."""

import logging

from queuekit.broker import Broker
from queuekit.persistence import Store
from queuekit.runtime import pause, run_role

log = logging.getLogger(__name__)


async def publish(settings, stop):
    store = Store(settings)
    while not stop.is_set():
        try:
            async with Broker(settings) as broker:
                while not stop.is_set():
                    intents = await store.pending_intents()
                    for intent in intents:
                        if stop.is_set():
                            break
                        await broker.publish(intent["job_id"], intent["priority"])
                        await store.mark_published(intent["id"])
                        log.info("published job_id=%s intent_id=%s", intent["job_id"], intent["id"])
                    if not intents:
                        await pause(stop, settings.retry_interval)
        except Exception as exc:
            log.warning("publisher_retry error=%s", type(exc).__name__)
            await pause(stop, settings.retry_interval)


if __name__ == "__main__":
    run_role(publish, drain=5)

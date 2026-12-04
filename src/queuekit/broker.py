"""Bounded RabbitMQ operations, with no automatic replay of old delivery tags."""

import asyncio
import logging
import os

import aio_pika
from pamqp.commands import Basic

from queuekit.config import Settings

log = logging.getLogger(__name__)


class Broker:
    def __init__(self, settings=None):
        self.settings = settings or Settings.from_env()
        self.connection = None
        self.channel = None
        self.queue = None

    async def __aenter__(self):
        try:
            async with asyncio.timeout(self.settings.broker_timeout):
                self.connection = await aio_pika.connect(
                    host=self.settings.broker_host,
                    login=os.getenv("RABBITMQ_USER", "queuekit"),
                    password=os.getenv("RABBITMQ_PASSWORD", "queuekit_local_broker"),
                    timeout=self.settings.broker_timeout,
                )
                self.channel = await self.connection.channel(
                    publisher_confirms=True,
                    on_return_raises=True,
                )
                self.queue = await self.channel.declare_queue(
                    self.settings.queue,
                    durable=True,
                    arguments={
                        "x-queue-type": "quorum",
                        "x-delivery-limit": -1,
                        "x-overflow": "reject-publish",
                    },
                    timeout=self.settings.broker_timeout,
                )
            return self
        except BaseException:
            await self.close()
            raise

    async def __aexit__(self, *args):
        await self.close()

    async def close(self):
        if self.connection is not None and not self.connection.is_closed:
            try:
                async with asyncio.timeout(self.settings.broker_timeout):
                    await self.connection.close()
            except Exception, asyncio.CancelledError:
                log.warning("broker_close_uncertain")

    async def publish(self, job_id, priority):
        async with asyncio.timeout(self.settings.broker_timeout):
            confirmation = await self.channel.default_exchange.publish(
                aio_pika.Message(
                    str(job_id).encode("ascii"),
                    priority=priority,
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    content_type="text/plain",
                ),
                routing_key=self.settings.queue,
                mandatory=True,
                timeout=self.settings.broker_timeout,
            )
            if not isinstance(confirmation, Basic.Ack):
                raise RuntimeError("Missing positive publisher confirmation")

    async def receive(self):
        # basic.get does not create a push consumer, iterator or prefetched buffer.
        async with asyncio.timeout(self.settings.broker_timeout):
            return await self.queue.get(fail=False, timeout=self.settings.broker_timeout)

    async def acknowledge(self, message):
        try:
            async with asyncio.timeout(self.settings.broker_timeout):
                await message.ack()
            return True
        except Exception:
            # This client's write failure cannot prove the ack was unsent. Retrying a
            # delivery tag could close the channel with an unknown-tag error. Closing
            # instead restores recoverability of any unacknowledged delivery.
            log.warning("ack_uncertain", extra={"delivery_tag": message.delivery_tag})
            await self.close()
            return False

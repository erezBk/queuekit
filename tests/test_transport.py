"""Production transport operations against real RabbitMQ, with unique owned queues."""

import asyncio
from uuid import uuid4

import pytest
from aio_pika.exceptions import DeliveryError

from queuekit.broker import Broker
from queuekit.config import Settings


def test_unresolved_delivery_is_redelivered_and_mandatory_return_is_not_confirmed():
    async def scenario():
        settings = Settings(queue=f"queuekit.transport.{uuid4().hex}")
        job_id = uuid4()
        try:
            async with Broker(settings) as broker:
                await broker.publish(job_id, 2)
                message = await broker.receive()
                assert message.body == str(job_id).encode()
                # Closing with no ack simulates interruption; do not replay the tag.
            async with Broker(settings) as broker:
                deadline = asyncio.get_running_loop().time() + 8
                while (message := await broker.receive()) is None:
                    assert asyncio.get_running_loop().time() < deadline
                    await asyncio.sleep(0.1)
                assert message.body == str(job_id).encode() and message.redelivered
                assert await broker.acknowledge(message) is True
                assert await broker.receive() is None
                # Fault control: delete the owned destination before a mandatory send.
                await broker.queue.delete(if_unused=False, if_empty=False)
                with pytest.raises(DeliveryError):
                    await broker.publish(uuid4(), 1)
        finally:
            async with Broker(settings) as broker:
                await broker.queue.delete(if_unused=False, if_empty=False)

    asyncio.run(scenario())

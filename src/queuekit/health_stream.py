"""One sampling loop per API process; slow subscribers retain only the latest snapshot."""

import asyncio
import json
import logging

from queuekit.health import empty, response

log = logging.getLogger(__name__)


class HealthStream:
    def __init__(self, health):
        self.health = health
        self.subscribers = set()
        self.wake = asyncio.Event()
        self.task = None

    def start(self):
        self.task = asyncio.create_task(self.run())

    async def close(self):
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def run(self):
        while True:
            await self.wake.wait()
            self.wake.clear()
            while self.subscribers:
                try:
                    data = await self.health.get()
                except Exception:
                    log.exception("health_stream_collection_failed")
                    data = response(empty("probe_failed"))
                frame = f"event: health\ndata: {json.dumps(data)}\n\n"
                for queue in tuple(self.subscribers):
                    if queue.full():
                        queue.get_nowait()
                    queue.put_nowait(frame)
                await asyncio.sleep(2)

    async def events(self):
        queue = asyncio.Queue(maxsize=1)
        self.subscribers.add(queue)
        self.wake.set()
        try:
            yield "retry: 3000\n\n"
            while True:
                yield await queue.get()
        finally:
            self.subscribers.discard(queue)

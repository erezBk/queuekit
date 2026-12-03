"""Shared signal, bounded drain, backoff and contextual logging support."""

import asyncio
import json
import logging
import signal

from queuekit.config import Settings


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(
            {
                "level": record.levelname.lower(),
                "module": record.name,
                "message": record.getMessage(),
            }
        )


async def pause(stop, seconds):
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except TimeoutError:
        pass


def run_role(role, drain=None):
    async def main():
        settings = Settings.from_env()
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        task = asyncio.create_task(role(settings, stop))
        stopped = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait((task, stopped), return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                await task
            else:
                try:
                    await asyncio.wait_for(asyncio.shield(task), drain or settings.drain_seconds)
                except TimeoutError:
                    logging.getLogger(__name__).warning("drain_bound_reached")
        finally:
            task.cancel()
            stopped.cancel()
            await asyncio.gather(task, stopped, return_exceptions=True)

    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    asyncio.run(main())

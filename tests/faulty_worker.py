"""Test-only unexpected heartbeat fault; action/receive/claim remain production code."""

import asyncio

from queuekit.runtime import run_role
from queuekit.worker import Worker


class FaultyWorker(Worker):
    async def heartbeat(self, job_id, token):
        await asyncio.sleep(0.1)
        raise RuntimeError("controlled unexpected heartbeat failure")


async def work(settings, stop):
    await FaultyWorker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

"""Test-only action gate; receive, claim, heartbeat and finalization stay production code."""

import asyncio
import os
import sys

from queuekit.runtime import run_role
from queuekit.worker import Worker


class GatedWorker(Worker):
    async def action(self, job):
        reader, writer = await asyncio.open_connection("127.0.0.1", int(sys.argv[1]))
        try:
            writer.write(f"{job.id}\n".encode())
            await writer.drain()
            async with asyncio.timeout(25):
                if await reader.readline() != b"release\n":
                    raise RuntimeError("Action gate closed without release")
            await self.ready.wait()
            if os.getenv("QUEUEKIT_TEST_PROGRESS_GATE") == "1":
                writer.write(b"progressing\n")
                await writer.drain()
            return await super().action(job)
        finally:
            writer.close()
            await writer.wait_closed()


async def work(settings, stop):
    await GatedWorker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

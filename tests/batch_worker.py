"""Bounded test-only item gates; no test controls enter production payloads or roles."""

import asyncio
import json
import sys

from queuekit.runtime import run_role
from queuekit.worker import Worker


class BatchWorker(Worker):
    async def gate(self, job, index, phase):
        reader, writer = await asyncio.open_connection("127.0.0.1", int(sys.argv[1]))
        try:
            writer.write(f"{job.id}\n".encode())
            writer.write(
                (
                    json.dumps(
                        {
                            "job_id": str(job.id),
                            "cycle": job.retry_cycle,
                            "attempt": job.attempts,
                            "index": index,
                            "phase": phase,
                        }
                    )
                    + "\n"
                ).encode()
            )
            await writer.drain()
            async with asyncio.timeout(25):
                if await reader.readline() != b"release\n":
                    raise RuntimeError("Batch gate closed without release")
            # A causal acknowledgement proves the gate was released and readiness
            # was rechecked before production progression resumes.
            await self.bounded(self.ready.wait())
            writer.write(b"progressing\n")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def batch_item(self, job, index):
        await self.gate(job, index, "before_action")
        await super().batch_item(job, index)

    async def checkpoint(self, job, token, expected):
        await self.gate(job, expected, "after_action")
        await super().checkpoint(job, token, expected)
        await self.gate(job, expected, "after_checkpoint")


async def work(settings, stop):
    await BatchWorker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

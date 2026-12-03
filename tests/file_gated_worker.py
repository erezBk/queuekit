"""Compose-only action gate; files live inside the owned disposable worker container."""

import asyncio
from pathlib import Path

from queuekit.runtime import run_role
from queuekit.worker import Worker


class GatedWorker(Worker):
    async def action(self, job):
        await asyncio.to_thread(Path("/tmp/queuekit-action-started").write_text, str(job.id))
        async with asyncio.timeout(60):
            for _ in range(1200):
                if await asyncio.to_thread(Path("/tmp/queuekit-action-release").exists):
                    break
                await asyncio.sleep(0.05)
            else:
                raise TimeoutError("Compose action gate was never released")
        await self.ready.wait()
        return await super().action(job)


async def work(settings, stop):
    await GatedWorker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

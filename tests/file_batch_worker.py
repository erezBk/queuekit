"""Disposable Compose counterpart to the socket item gates."""

import asyncio
import json
from pathlib import Path

from batch_worker import BatchWorker

from queuekit.runtime import run_role


class FileBatchWorker(BatchWorker):
    async def gate(self, job, index, phase):
        event = {
            "job_id": str(job.id),
            "cycle": job.retry_cycle,
            "attempt": job.attempts,
            "index": index,
            "phase": phase,
        }
        name = f"{job.retry_cycle}-{job.attempts}-{index}-{phase}"
        temporary = Path("/tmp/queuekit-batch-event-next")
        await asyncio.to_thread(temporary.write_text, json.dumps(event))
        await asyncio.to_thread(temporary.replace, "/tmp/queuekit-batch-event")
        async with asyncio.timeout(60):
            for _ in range(1200):
                if await asyncio.to_thread(Path(f"/tmp/queuekit-release-{name}").exists):
                    break
                await asyncio.sleep(0.05)
            else:
                raise TimeoutError("Compose item gate was never released")
        await self.bounded(self.ready.wait())


async def work(settings, stop):
    await FileBatchWorker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

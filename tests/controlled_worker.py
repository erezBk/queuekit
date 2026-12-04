"""Test-only startup control: outcomes keyed by job ID, cycle and committed attempt."""

import json
import sys

from queuekit.runtime import run_role
from queuekit.worker import Worker


async def work(settings, stop):
    failures = {tuple(item) for item in json.loads(sys.argv[1])}
    await Worker(
        settings,
        stop,
        webhook_outcome=lambda job: (str(job.id), job.retry_cycle, job.attempts) not in failures,
    ).run()


if __name__ == "__main__":
    run_role(work)

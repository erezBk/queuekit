"""Unexpected reporting failure in a test-only worker entry point."""

from queuekit.runtime import run_role
from queuekit.worker import Worker


class FaultyPresenceWorker(Worker):
    async def presence(self):
        raise RuntimeError("controlled reporter failure")


async def work(settings, stop):
    await FaultyPresenceWorker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

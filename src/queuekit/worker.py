"""One idle-gated delivery and one leased mock action at a time per worker process."""

import asyncio
import logging
import random
import time
from uuid import UUID, uuid4

import psycopg
from aio_pika.exceptions import AMQPException, ChannelInvalidStateError

from queuekit.broker import Broker
from queuekit.persistence import Store
from queuekit.runtime import pause, run_role

log = logging.getLogger(__name__)


class OwnershipLost(Exception):
    pass


class SimulatedFailure(Exception):
    error = {"code": "simulated_failure", "message": "Mock webhook failed."}


class Worker:
    def __init__(self, settings, stop, *, webhook_outcome=None):
        self.settings, self.stop = settings, stop
        self.store = Store(settings)
        self.webhook_outcome = webhook_outcome
        self.id = uuid4()
        self.deadline = 0
        self.ready = asyncio.Event()
        self.outage_deadline = None

    def establish(self, started, ttl):
        self.deadline = started + min(ttl, self.settings.lease_seconds) - self.settings.lease_margin
        if time.monotonic() >= self.deadline:
            raise OwnershipLost

    async def bounded(self, operation):
        async with asyncio.timeout_at(self.deadline):
            return await operation

    async def resolve(self, job_id, token, until):
        while True:
            try:
                started = time.monotonic()
                async with asyncio.timeout_at(until):
                    claim = await self.store.reconcile_claim(job_id, token)
                if claim.kind == "owned":
                    self.establish(started, claim.ttl)
                return claim
            except OwnershipLost:
                raise
            except psycopg.Error, TimeoutError, OSError:
                if time.monotonic() + self.settings.retry_interval >= until:
                    raise
                await asyncio.sleep(self.settings.retry_interval)

    def pause_ownership(self):
        self.ready.clear()
        if self.outage_deadline is None:
            log.warning("ownership_paused worker_id=%s", self.id)
            self.outage_deadline = min(self.deadline, time.monotonic() + self.settings.outage_wait)

    async def heartbeat(self, job_id, token):
        while True:
            await self.bounded(asyncio.sleep(self.settings.heartbeat_seconds))
            try:
                if not self.ready.is_set():
                    claim = await self.resolve(job_id, token, self.outage_deadline)
                    if claim.kind != "owned":
                        raise OwnershipLost
                else:
                    started = time.monotonic()
                    ttl = await self.bounded(self.store.renew(job_id, token))
                    if ttl is None:
                        raise OwnershipLost
                    self.establish(started, ttl)
                self.outage_deadline = None
                self.ready.set()
            except psycopg.Error, TimeoutError, OSError:
                self.pause_ownership()
                # Never renew blindly after an ambiguous renewal. A fresh locked
                # read serializes with the original transaction before resuming.
                try:
                    claim = await self.resolve(job_id, token, self.outage_deadline)
                except psycopg.Error, TimeoutError, OSError:
                    raise OwnershipLost from None
                if claim.kind != "owned":
                    raise OwnershipLost from None
                self.outage_deadline = None
                self.ready.set()

    async def watch_lease(self):
        # Driver cancellation can itself require cleanup. This independent task
        # stops local progression at the lease budget even while DB cleanup waits.
        while True:
            deadline = min(self.deadline, self.outage_deadline or float("inf"))
            if time.monotonic() >= deadline:
                raise OwnershipLost
            await asyncio.sleep(min(self.settings.retry_interval, deadline - time.monotonic()))

    async def email(self):
        await asyncio.sleep(
            random.uniform(self.settings.email_delay_min, self.settings.email_delay_max)
        )
        await self.ready.wait()
        return {"message_id": f"mock-email-{uuid4()}"}

    async def action(self, job):
        if job.type == "email":
            return await self.email()
        if job.type == "report":
            await asyncio.sleep(random.uniform(3, 5))
            await self.ready.wait()
            return {"file_url": f"https://example.com/mock-reports/{uuid4()}"}
        if job.type != "webhook":
            raise RuntimeError("Unsupported claimed job type")
        await asyncio.sleep(random.uniform(1, 2))
        await self.ready.wait()
        success = self.webhook_outcome(job) if self.webhook_outcome else random.random() < 0.8
        if not success:
            raise SimulatedFailure
        return {"status_code": 200}

    async def batch_item(self, job, index):
        """One simulated item action. Its durable checkpoint follows separately."""
        await asyncio.sleep(0.2)

    async def checkpoint(self, job, token, expected):
        # Retain the returned action and expected prefix across uncertain writes.
        # Only a serialized same-owner read can permit another write; this loop
        # never calls the item action again.
        until = min(self.deadline, time.monotonic() + self.settings.outage_wait)
        may_write = True
        while True:
            try:
                await self.bounded(self.ready.wait())
                async with asyncio.timeout_at(min(until, self.deadline)):
                    state = await (
                        self.store.checkpoint(job.id, token, expected)
                        if may_write
                        else self.store.reconcile_checkpoint(job.id, token, expected)
                    )
                if state == "confirmed":
                    return
                if state == "lost":
                    raise OwnershipLost
                may_write = True
            except psycopg.Error, TimeoutError, OSError:
                may_write = False
                self.pause_ownership()
            if time.monotonic() + self.settings.retry_interval >= min(until, self.deadline):
                raise OwnershipLost
            await asyncio.sleep(self.settings.retry_interval)

    async def batch(self, job, token):
        total = len(job.payload["items"])
        for index in range(job.progress["completed_items"], total):
            await self.bounded(self.ready.wait())
            await self.batch_item(job, index)
            await self.checkpoint(job, token, index)
        return {"total_items": total, "processed_items": total}

    async def finalize(self, job_id, token, result, *, failed=False):
        mutate = self.store.fail if failed else self.store.complete
        reconcile = self.store.reconcile_failure if failed else self.store.reconcile_completion
        recorded = "failed" if failed else "completed"
        until = min(self.deadline, time.monotonic() + self.settings.outage_wait)
        may_write = True
        while True:
            try:
                await self.bounded(self.ready.wait())
                async with asyncio.timeout_at(min(until, self.deadline)):
                    if may_write:
                        if await mutate(job_id, token, result):
                            return True
                        may_write = False
                    state = await reconcile(job_id, token)
                if state == recorded:
                    return True
                if state == "lost":
                    return False
                # A fresh serialized read proved unresolved, valid ownership.
                may_write = True
            except psycopg.Error, TimeoutError, OSError:
                # Until reconciliation succeeds, never issue another write or action.
                may_write = False
                self.pause_ownership()
            if time.monotonic() + self.settings.retry_interval >= min(until, self.deadline):
                return False
            await asyncio.sleep(self.settings.retry_interval)

    async def execute(self, job, token):
        job_id = job.id
        self.outage_deadline = None
        self.ready.set()
        heartbeat = asyncio.create_task(self.heartbeat(job_id, token))
        action = asyncio.create_task(
            self.batch(job, token) if job.type == "batch" else self.action(job)
        )
        watchdog = asyncio.create_task(self.watch_lease())
        finalization = None
        try:
            done, _ = await asyncio.wait(
                (action, heartbeat, watchdog), return_when=asyncio.FIRST_COMPLETED
            )
            for task in (heartbeat, watchdog):
                if task in done:
                    await task  # Propagate unexpected faults, including heartbeat errors.
                    raise RuntimeError("Lease supervision exited unexpectedly")
            if time.monotonic() >= self.deadline:
                raise OwnershipLost
            failed = False
            try:
                result = await action
            except SimulatedFailure as exc:
                result, failed = exc.error, True
            finalization = asyncio.create_task(self.finalize(job_id, token, result, failed=failed))
            done, _ = await asyncio.wait(
                (finalization, heartbeat, watchdog), return_when=asyncio.FIRST_COMPLETED
            )
            for task in (heartbeat, watchdog):
                if task in done:
                    await task
                    raise RuntimeError("Lease supervision exited unexpectedly")
            if await finalization:
                log.info(
                    "outcome_recorded worker_id=%s job_id=%s token=%s failed=%s",
                    self.id,
                    job_id,
                    token,
                    failed,
                )
            else:
                log.warning("outcome_not_confirmed worker_id=%s job_id=%s", self.id, job_id)
        finally:
            tasks = [heartbeat, action, watchdog] + ([finalization] if finalization else [])
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def delivery(self, broker, message):
        try:
            job_id = UUID(message.body.decode("ascii"))
        except ValueError, UnicodeError:
            log.warning("invalid_prompt delivery_tag=%s", message.delivery_tag)
            await broker.acknowledge(message)
            return
        until = time.monotonic() + self.settings.outage_wait
        while True:
            token = uuid4()
            started = time.monotonic()
            try:
                async with asyncio.timeout_at(until):
                    claim = await self.store.claim(job_id, self.id, token)
                if claim.kind == "owned":
                    self.establish(started, claim.ttl)
            except OwnershipLost:
                raise
            except psycopg.Error, TimeoutError, OSError:
                claim = await self.resolve(job_id, token, until)
            if claim.kind != "pending":
                break
            if claim.job.attempts >= claim.job.max_attempts:
                raise RuntimeError("Pending job has exhausted stored budget")
            if time.monotonic() >= until:
                raise TimeoutError("Claim reconciliation bound reached")
            if self.stop.is_set():
                return  # Unresolved delivery returns when transport closes.
            # Only a serialized, confirmed pending state permits a fresh token/claim.
        if claim.kind == "owned":
            await self.bounded(broker.acknowledge(message))
            if time.monotonic() >= self.deadline:
                raise OwnershipLost
            log.info("claimed worker_id=%s job_id=%s token=%s", self.id, job_id, token)
            await self.execute(claim.job, token)
        else:
            log.info("duplicate_disposition job_id=%s state=%s", job_id, claim.kind)
            await broker.acknowledge(message)

    async def run(self):
        while not self.stop.is_set():
            try:
                await self.store.register_worker(self.id)
                async with Broker(self.settings) as broker:
                    while not self.stop.is_set() and not broker.connection.is_closed:
                        # Probe DB before each receive. An observed DB outage pauses receives.
                        await self.store.register_worker(self.id)
                        if self.stop.is_set():
                            break
                        message = await broker.receive()
                        if message is None:
                            await pause(self.stop, self.settings.retry_interval)
                        elif not self.stop.is_set():
                            await self.delivery(broker, message)
            except (
                psycopg.Error,
                TimeoutError,
                OSError,
                AMQPException,
                ChannelInvalidStateError,
                OwnershipLost,
            ) as exc:
                log.warning("worker_pause worker_id=%s error=%s", self.id, type(exc).__name__)
                await pause(self.stop, self.settings.retry_interval)


async def work(settings, stop):
    await Worker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

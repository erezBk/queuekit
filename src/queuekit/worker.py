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

log = logging.getLogger("queuekit.worker")


class OwnershipLost(Exception):
    pass


class SimulatedFailure(Exception):
    error = {"code": "simulated_failure", "message": "Mock webhook failed."}


class ExecutionTimeout(Exception):
    error = {
        "code": "execution_timeout",
        "message": "Job execution exceeded its runtime limit.",
    }


class Worker:
    def __init__(self, settings, stop, *, webhook_outcome=None):
        self.settings, self.stop = settings, stop
        self.store = Store(settings)
        self.webhook_outcome = webhook_outcome
        self.id = uuid4()
        self.deadline = 0
        self.ready = asyncio.Event()
        self.outage_deadline = None
        self.mode, self.current_job_id = "idle", None
        self.presence_changed = asyncio.Event()
        self.draining_reported = asyncio.Event()
        self.shutdown_deadline = None

    def report_mode(self, mode, job_id=None):
        self.mode = "draining" if self.stop.is_set() else mode
        self.current_job_id = job_id
        self.presence_changed.set()
        log.info("worker_mode", extra={"worker_id": self.id, "job_id": job_id, "state": self.mode})

    async def presence(self):
        while True:
            self.presence_changed.clear()
            mode = "draining" if self.stop.is_set() else self.mode
            try:
                await self.store.report_presence(self.id, mode, self.current_job_id)
                if mode == "draining":
                    self.draining_reported.set()
            except (psycopg.Error, TimeoutError, OSError) as exc:
                log.warning(
                    "presence_retry", extra={"worker_id": self.id, "error_type": type(exc).__name__}
                )
                await asyncio.sleep(self.settings.retry_interval)
                continue
            try:
                await asyncio.wait_for(
                    self.presence_changed.wait(), self.settings.presence_interval
                )
            except TimeoutError:
                pass

    async def observe_stop(self):
        await self.stop.wait()
        self.shutdown_deadline = time.monotonic() + self.settings.drain_seconds
        self.report_mode("draining", self.current_job_id)

    async def run(self):
        receiver = asyncio.create_task(self.receive_loop())
        reporter = asyncio.create_task(self.presence())
        stopping = asyncio.create_task(self.observe_stop())
        try:
            done, _ = await asyncio.wait((receiver, reporter), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                await task
            if reporter in done:
                raise RuntimeError("Presence reporting exited unexpectedly")
            if self.stop.is_set():
                # Idle shutdown may finish the receiver before the reporter wakes.
                # Give its serialized draining report a small best-effort window,
                # always inside the existing drain deadline, never after it.
                self.report_mode("draining", self.current_job_id)
                until = self.shutdown_deadline or time.monotonic()
                budget = min(0.2, max(0, until - time.monotonic()))
                try:
                    await asyncio.wait_for(self.draining_reported.wait(), budget)
                except TimeoutError:
                    pass
        finally:
            for task in (receiver, reporter, stopping):
                task.cancel()
            await asyncio.gather(receiver, reporter, stopping, return_exceptions=True)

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
            log.warning("ownership_paused", extra={"worker_id": self.id})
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

    async def timed_action(self, job, token):
        # Keep this timer inside execution, outside finalization/reconciliation.
        # A DB operation's own TimeoutError is not an execution timeout.
        deadline = asyncio.get_running_loop().time() + self.settings.job_timeout_seconds
        budget = asyncio.timeout_at(deadline)
        try:
            async with budget:
                result = await (self.batch(job, token) if job.type == "batch" else self.action(job))
                # Reject late completion even if a delayed event loop has not yet
                # delivered the timer's cancellation callback.
                if asyncio.get_running_loop().time() >= deadline:
                    raise ExecutionTimeout
                return result
        except TimeoutError:
            if budget.expired():
                raise ExecutionTimeout from None
            raise

    async def execute(self, job, token):
        job_id = job.id
        self.outage_deadline = None
        self.ready.set()
        heartbeat = asyncio.create_task(self.heartbeat(job_id, token))
        action = asyncio.create_task(self.timed_action(job, token))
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
            except (SimulatedFailure, ExecutionTimeout) as exc:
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
                    "outcome_recorded",
                    extra={
                        "worker_id": self.id,
                        "job_id": job_id,
                        "attempt_token": token,
                        "failed": failed,
                    },
                )
            else:
                log.warning(
                    "outcome_not_confirmed",
                    extra={"worker_id": self.id, "job_id": job_id, "attempt_token": token},
                )
        finally:
            tasks = [heartbeat, action, watchdog] + ([finalization] if finalization else [])
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def delivery(self, broker, message):
        try:
            job_id = UUID(message.body.decode("ascii"))
        except ValueError, UnicodeError:
            log.warning("invalid_prompt", extra={"delivery_tag": message.delivery_tag})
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
            self.report_mode("busy", job_id)
            await self.bounded(broker.acknowledge(message))
            if time.monotonic() >= self.deadline:
                raise OwnershipLost
            log.info(
                "claimed", extra={"worker_id": self.id, "job_id": job_id, "attempt_token": token}
            )
            try:
                await self.execute(claim.job, token)
            finally:
                self.report_mode("idle")
        else:
            log.info("duplicate_disposition", extra={"job_id": job_id, "state": claim.kind})
            await broker.acknowledge(message)

    async def receive_loop(self):
        while not self.stop.is_set():
            try:
                await self.store.register_worker(self.id)
                async with Broker(self.settings) as broker:
                    log.info("worker_connected", extra={"worker_id": self.id})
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
                self.report_mode("idle")
                log.warning(
                    "worker_pause", extra={"worker_id": self.id, "error_type": type(exc).__name__}
                )
                await pause(self.stop, self.settings.retry_interval)


async def work(settings, stop):
    await Worker(settings, stop).run()


if __name__ == "__main__":
    run_role(work)

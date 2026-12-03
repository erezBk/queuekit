"""Report and resumable batch contracts through the production Store."""

import asyncio
from uuid import uuid4

import pytest

from queuekit.models import Submission
from queuekit.persistence import Store


def batch(items=None):
    return Submission.model_validate(
        {"type": "batch", "payload": {"items": items if items is not None else ["A", "B", "C"]}}
    )


def test_new_types_preserve_payload_and_initialize_only_batch_progress():
    async def scenario():
        store = Store()
        for submission in (
            batch([None, [1, {"x": False}], "same", "same"]),
            Submission.model_validate(
                {"type": "report", "payload": {"report_type": "sales", "parameters": {}}}
            ),
        ):
            job, created = await store.submit(submission)
            assert created and job.payload == submission.payload
            assert job.result is None and job.status == "pending"
            assert len((await store.inspect(job.id))["intents"]) == 1
            assert job.progress == (
                {"completed_items": 0, "total_items": 4, "percent": 0}
                if job.type == "batch"
                else None
            )
            assert await store.get(job.id) == job

    asyncio.run(scenario())


def test_checkpoint_confirms_one_step_without_changing_ownership_or_attempt():
    async def scenario():
        store = Store()
        job, _ = await store.submit(batch())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        before = await store.reconcile_claim(job.id, token)
        history = await store.inspect(job.id)
        assert await store.checkpoint(job.id, uuid4(), 0) == "lost"
        assert await store.reconcile_checkpoint(job.id, token, 0) == "retryable"
        with pytest.raises(RuntimeError):
            await store.checkpoint(job.id, token, 1)
        assert await store.checkpoint(job.id, token, 0) == "confirmed"
        assert await store.checkpoint(job.id, token, 0) == "confirmed"
        assert await store.reconcile_checkpoint(job.id, token, 0) == "confirmed"
        current = await store.get(job.id)
        assert current.progress == {"completed_items": 1, "total_items": 3, "percent": 33.33}
        assert current.result is None and current.status == "processing"
        assert current.attempts == 1 and (await store.inspect(job.id)) == history
        after = await store.reconcile_claim(job.id, token)
        assert 0 < after.ttl <= before.ttl
        assert after.token == token

    asyncio.run(scenario())


def test_batch_completion_requires_durable_full_prefix_and_derives_summary():
    async def scenario():
        store = Store()
        job, _ = await store.submit(batch())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        assert await store.complete(job.id, token, {}) is False
        for index, percent in ((0, 33.33), (1, 66.67), (2, 100)):
            assert await store.checkpoint(job.id, token, index) == "confirmed"
            current = await store.get(job.id)
            assert current.progress["percent"] == percent
            assert current.result is None and current.status == "processing"
        assert await store.complete(job.id, token, {"processed_items": 99}) is True
        completed = await store.get(job.id)
        assert completed.result == {"total_items": 3, "processed_items": 3}
        assert completed.status == "completed"
        assert await store.checkpoint(job.id, token, 2) == "lost"

    asyncio.run(scenario())


@pytest.mark.parametrize("rollback", [False, True])
def test_uncertain_checkpoint_waits_for_original_transaction(isolated_database, rollback):
    import psycopg
    from faults import commit_fault

    async def scenario():
        store = Store()
        job, _ = await store.submit(batch())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        async with commit_fault(job.id, "UPDATE", "jobs", "id", rollback=rollback) as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            original = asyncio.create_task(Store(conninfo=dsn).checkpoint(job.id, token, 0))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            verification = asyncio.create_task(store.reconcile_checkpoint(job.id, token, 0))
            await asyncio.sleep(0.15)
            assert not verification.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            assert await asyncio.wait_for(verification, 3) == (
                "retryable" if rollback else "confirmed"
            )
            await asyncio.wait_for(finished.wait(), 3)
        assert await store.checkpoint(job.id, token, 0) == "confirmed"
        assert (await store.get(job.id)).progress["completed_items"] == 1
        assert len((await store.inspect(job.id))["attempts"]) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("prefix", [0, 1, 3])
def test_recovery_preserves_prefix_exhausts_and_manual_retry_resets(isolated_database, prefix):
    import psycopg
    from test_recovery import expire

    from queuekit.models import Rejection

    async def scenario():
        store = Store()
        job, _ = await store.submit(batch())
        worker = uuid4()
        await store.register_worker(worker)
        old = []
        for number in (1, 2, 3):
            token = uuid4()
            claim = await store.claim(job.id, worker, token)
            assert claim.job.progress["completed_items"] == (0 if number == 1 else prefix)
            if number == 1:
                for index in range(prefix):
                    await store.checkpoint(job.id, token, index)
            await expire(job.id)
            assert await store.checkpoint(job.id, token, 0) == "lost"
            assert await store.recover(job.id, token)
            old.append(token)
            current = await store.get(job.id)
            assert current.progress["completed_items"] == prefix
            assert current.result is None
            if number < 3:
                assert current.status == "scheduled"
                async with await psycopg.AsyncConnection.connect() as control:
                    await control.execute(
                        "UPDATE jobs SET available_at=clock_timestamp() WHERE id=%s", (job.id,)
                    )
                assert await store.promote_due() == 1
            else:
                assert current.status == "failed" and current.attempts == 3
                assert (await store.claim(job.id, worker, uuid4())).kind == "failed"
        with pytest.raises(Rejection):
            await store.retry(job.id, 2)
        retried = await store.retry(job.id, 1)
        assert retried.progress["completed_items"] == 0 and retried.retry_cycle == 2
        new = uuid4()
        await store.claim(job.id, worker, new)
        # Matching counts after a reset or later-owner advance are never an old receipt.
        for token in old:
            assert await store.reconcile_checkpoint(job.id, token, 0) == "lost"
        await store.checkpoint(job.id, new, 0)
        for token in old:
            assert await store.reconcile_checkpoint(job.id, token, 0) == "lost"
        assert len((await store.inspect(job.id))["attempts"]) == 4

    asyncio.run(scenario())


def test_checkpoint_bounds_types_regressions_and_cancelled_prefix(isolated_database):
    from test_recovery import expire

    async def scenario():
        store = Store()
        worker = uuid4()
        await store.register_worker(worker)
        report, _ = await store.submit(
            Submission.model_validate(
                {"type": "report", "payload": {"report_type": "x", "parameters": {}}}
            )
        )
        token = uuid4()
        await store.claim(report.id, worker, token)
        with pytest.raises(ValueError):
            await store.checkpoint(report.id, token, 0)
        job, _ = await store.submit(batch())
        token = uuid4()
        await store.claim(job.id, worker, token)
        for invalid in (-1, 3, True, 0.5):
            with pytest.raises(ValueError):
                await store.checkpoint(job.id, token, invalid)
        await store.checkpoint(job.id, token, 0)
        await store.checkpoint(job.id, token, 1)
        with pytest.raises(RuntimeError):
            await store.reconcile_checkpoint(job.id, token, 0)
        await expire(job.id)
        await store.recover(job.id, token)
        cancelled = await store.cancel(job.id)
        assert cancelled.progress == {"completed_items": 2, "total_items": 3, "percent": 66.67}
        assert (await store.claim(job.id, worker, uuid4())).kind == "cancelled"
        assert await store.checkpoint(job.id, token, 2) == "lost"

    asyncio.run(scenario())


def test_checkpoint_waits_for_lock_then_rejects_expiry_and_preserves_winning_prefix(
    isolated_database,
):
    import psycopg
    from test_recovery import expire

    async def scenario():
        store = Store()
        worker = uuid4()
        await store.register_worker(worker)
        for expired in (False, True):
            job, _ = await store.submit(batch())
            token = uuid4()
            await store.claim(job.id, worker, token)
            async with await psycopg.AsyncConnection.connect() as controller:
                await controller.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job.id,))
                await controller.execute(
                    "UPDATE jobs SET lease_expires_at=clock_timestamp()+interval '0.05 seconds' "
                    "WHERE id=%s",
                    (job.id,),
                )
                write = asyncio.create_task(store.checkpoint(job.id, token, 0))
                async with await psycopg.AsyncConnection.connect() as observer:
                    async with asyncio.timeout(2):
                        while True:
                            blocked = await (
                                await observer.execute(
                                    "SELECT 1 FROM pg_stat_activity "
                                    "WHERE %s=ANY(pg_blocking_pids(pid))",
                                    (controller.info.backend_pid,),
                                )
                            ).fetchone()
                            if blocked:
                                break
                            await asyncio.sleep(0.01)
                await asyncio.sleep(0.08)
                if not expired:
                    await controller.execute(
                        "UPDATE jobs SET lease_expires_at=clock_timestamp()+interval '30 seconds' "
                        "WHERE id=%s",
                        (job.id,),
                    )
            assert await write == ("lost" if expired else "confirmed")
            await expire(job.id)
            assert await store.recover(job.id, token)
            assert (await store.get(job.id)).progress["completed_items"] == (0 if expired else 1)
            assert await store.checkpoint(job.id, token, 0) == "lost"

    asyncio.run(scenario())


@pytest.mark.parametrize("first", ["checkpoint", "complete"])
def test_last_checkpoint_and_completion_serialize_under_job_lock(isolated_database, first):
    import psycopg
    from faults import commit_fault

    async def scenario():
        store = Store()
        job, _ = await store.submit(batch(["one"]))
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        if first == "complete":
            await store.checkpoint(job.id, token, 0)
        async with commit_fault(job.id, "UPDATE", "jobs", "id") as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            ambiguous = Store(conninfo=dsn)
            original = asyncio.create_task(
                ambiguous.checkpoint(job.id, token, 0)
                if first == "checkpoint"
                else ambiguous.complete(job.id, token, {})
            )
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            second = asyncio.create_task(
                store.complete(job.id, token, {})
                if first == "checkpoint"
                else store.checkpoint(job.id, token, 0)
            )
            await asyncio.sleep(0.1)
            assert not second.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            assert await asyncio.wait_for(second, 3) == (True if first == "checkpoint" else "lost")
            await asyncio.wait_for(finished.wait(), 3)
        done = await store.get(job.id)
        assert done.status == "completed" and done.progress["percent"] == 100
        assert done.result == {"total_items": 1, "processed_items": 1}

    asyncio.run(scenario())


@pytest.mark.parametrize("reset", [False, True])
def test_unknown_checkpoint_cannot_be_confirmed_by_replacement_or_new_cycle(
    isolated_database, reset
):
    import psycopg
    from faults import commit_fault
    from test_recovery import expire

    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(max_attempts=1 if reset else 3))
        job, _ = await store.submit(batch())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        async with commit_fault(job.id, "UPDATE", "jobs", "id") as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            original = asyncio.create_task(Store(conninfo=dsn).checkpoint(job.id, token, 0))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            await asyncio.wait_for(finished.wait(), 3)
        await expire(job.id)
        assert await store.reconcile_checkpoint(job.id, token, 0) == "lost"
        assert await store.recover(job.id, token)
        if reset:
            await store.retry(job.id, 1)
        else:
            async with await psycopg.AsyncConnection.connect() as controller:
                await controller.execute(
                    "UPDATE jobs SET available_at=clock_timestamp() WHERE id=%s", (job.id,)
                )
            await store.promote_due()
        replacement = uuid4()
        await store.claim(job.id, worker, replacement)
        if reset:
            await store.checkpoint(job.id, replacement, 0)
        # Same count (1), different token/cycle: never evidence for the uncertain caller.
        assert (await store.get(job.id)).progress["completed_items"] == 1
        assert await store.reconcile_checkpoint(job.id, token, 0) == "lost"
        assert await store.checkpoint(job.id, token, 0) == "lost"

    asyncio.run(scenario())

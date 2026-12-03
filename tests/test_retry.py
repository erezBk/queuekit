"""Failure and guarded retry behavior through Store with PostgreSQL."""

import asyncio
from uuid import uuid4

import psycopg
import pytest

from queuekit.models import Rejection, Submission
from queuekit.persistence import Store

ERROR = {"code": "simulated_failure", "message": "Mock webhook failed."}


def webhook():
    return Submission.model_validate(
        {
            "type": "webhook",
            "payload": {"url": "https://example.com/hook", "data": {}},
        }
    )


def test_failures_persist_default_backoff_and_exhaust_the_stored_budget():
    async def scenario():
        store = Store()
        job, _ = await store.submit(webhook())
        worker = uuid4()
        await store.register_worker(worker)
        started = None
        for number, delay in ((1, 30), (2, 60), (3, None)):
            token = uuid4()
            claim = await store.claim(job.id, worker, token)
            assert claim.kind == "owned" and claim.job.error is None
            started = started or claim.job.started_at
            assert await store.fail(job.id, uuid4(), ERROR) is False
            assert await store.fail(job.id, token, ERROR) is True
            assert await store.fail(job.id, token, ERROR) is False
            assert await store.reconcile_failure(job.id, token) == "failed"
            current = await store.get(job.id)
            snapshot = await store.inspect(job.id)
            attempt = snapshot["attempts"][-1]
            assert current.attempts == number and current.retry_cycle == 1
            assert current.error == attempt["error"] == ERROR
            assert attempt["outcome"] == "failed"
            assert current.started_at == started and current.result is None
            assert len(snapshot["intents"]) == number
            if delay is not None:
                assert current.status == "scheduled" and current.finished_at is None
                assert (
                    current.available_at - attempt["outcome_recorded_at"]
                ).total_seconds() == delay
                # Setup control advances durable eligibility without replacing DB time.
                async with await psycopg.AsyncConnection.connect() as control:
                    await control.execute(
                        "UPDATE jobs SET available_at=clock_timestamp() WHERE id=%s",
                        (job.id,),
                    )
                await store.promote_due()
                assert (await store.get(job.id)).error == ERROR
            else:
                assert current.status == "failed"
                assert current.finished_at == attempt["outcome_recorded_at"]
                await store.promote_due()
                assert await store.get(job.id) == current

    asyncio.run(scenario())


def test_manual_retry_arbitrates_one_new_cycle_and_preserves_identity_and_history():
    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(max_attempts=1))
        key = str(uuid4())
        body = webhook()
        job, _ = await store.submit(body, key)
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        await store.fail(job.id, token, ERROR)
        before = await store.inspect(job.id)
        results = await asyncio.gather(
            *(store.retry(job.id, 1) for _ in range(5)),
            return_exceptions=True,
        )
        accepted = [result for result in results if not isinstance(result, Exception)]
        assert len(accepted) == 1
        for result in results:
            if isinstance(result, Exception):
                assert isinstance(result, Rejection)
                assert (result.status, result.code) == (409, "retry_conflict")
                assert result.details == {"current_status": "pending", "current_retry_cycle": 2}
        current = await store.get(job.id)
        assert accepted == [current]
        assert (current.status, current.attempts, current.retry_cycle, current.max_attempts) == (
            "pending",
            0,
            2,
            1,
        )
        assert current.started_at is current.finished_at is current.error is current.result is None
        assert (current.id, current.payload, current.created_at, current.priority) == (
            job.id,
            job.payload,
            job.created_at,
            job.priority,
        )
        after = await store.inspect(job.id)
        assert after["attempts"] == before["attempts"]
        assert len(after["intents"]) == 2
        assert await store.submit(body, key) == (current, False)
        assert await store.reconcile_failure(job.id, token) == "failed"
        token = uuid4()
        await store.claim(job.id, worker, token)
        await store.fail(job.id, token, ERROR)
        with pytest.raises(Rejection) as stale:
            await store.retry(job.id, 1)
        assert stale.value.details == {"current_status": "failed", "current_retry_cycle": 2}
        assert (await store.get(job.id)).retry_cycle == 2
        with pytest.raises(Rejection) as missing:
            await store.retry(uuid4(), 1)
        assert missing.value.code == "job_not_found"

    asyncio.run(scenario())


def test_failure_samples_time_after_lock_and_rejects_expired_ownership():
    from queuekit.config import Settings

    async def scenario():
        store = Store(
            Settings(lease_seconds=0.6, heartbeat_seconds=0.15, lease_margin=0.1, db_timeout=0.2)
        )
        job, _ = await store.submit(webhook())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job.id,))
            await control.execute(
                "UPDATE jobs SET lease_expires_at=clock_timestamp()+interval '0.05 seconds' "
                "WHERE id=%s",
                (job.id,),
            )
            finalization = asyncio.create_task(store.fail(job.id, token, ERROR))
            await asyncio.sleep(0.1)
            assert not finalization.done()
        assert await finalization is False
        assert await store.reconcile_failure(job.id, token) == "lost"
        assert (await store.get(job.id)).status == "processing"
        attempt = (await store.inspect(job.id))["attempts"][0]
        assert attempt["outcome"] is attempt["error"] is None

    asyncio.run(scenario())


def test_missing_or_mismatched_attempt_rolls_back_failure():
    async def scenario():
        store = Store()
        worker = uuid4()
        await store.register_worker(worker)
        for mismatch in (False, True):
            job, _ = await store.submit(webhook())
            token = uuid4()
            await store.claim(job.id, worker, token)
            async with await psycopg.AsyncConnection.connect() as control:
                if mismatch:
                    await control.execute(
                        "UPDATE job_attempts SET attempt_number=2 WHERE ownership_token=%s",
                        (token,),
                    )
                else:
                    await control.execute(
                        "DELETE FROM job_attempts WHERE ownership_token=%s", (token,)
                    )
            before = await store.get(job.id)
            with pytest.raises(RuntimeError, match="unresolved matching attempt"):
                await store.fail(job.id, token, ERROR)
            assert await store.get(job.id) == before
            with pytest.raises(RuntimeError, match="unresolved matching attempt"):
                await store.reconcile_failure(job.id, token)
            assert all(a["outcome"] is None for a in (await store.inspect(job.id))["attempts"])

    asyncio.run(scenario())


def test_manual_batch_retry_resets_checkpoint_without_deleting_history():
    from psycopg.types.json import Jsonb

    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(max_attempts=1))
        job, _ = await store.submit(webhook())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        await store.fail(job.id, token, ERROR)
        # Future batch fixture; batch submission remains unsupported in this release.
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute(
                "UPDATE jobs SET type='batch',payload=%s,completed_item_count=1 WHERE id=%s",
                (Jsonb({"items": ["first", "second"]}), job.id),
            )
        retried = await store.retry(job.id, 1)
        assert retried.progress == {"completed_items": 0, "total_items": 2, "percent": 0}
        assert len((await store.inspect(job.id))["attempts"]) == 1

    asyncio.run(scenario())


def test_unrepresentable_persisted_attempt_deadline_leaves_no_partial_failure():
    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(retry_base_seconds=1e10, max_attempts=1))
        job, _ = await store.submit(webhook())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        # A legacy job may retain a budget larger than current new-job settings.
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute(
                "UPDATE jobs SET max_attempts=100,attempts=98 WHERE id=%s", (job.id,)
            )
        await store.claim(job.id, worker, token)
        before = await store.get(job.id)
        with pytest.raises(ValueError, match="cannot be represented"):
            await store.fail(job.id, token, ERROR)
        assert await store.get(job.id) == before
        assert (await store.inspect(job.id))["attempts"][0]["outcome"] is None

    asyncio.run(scenario())

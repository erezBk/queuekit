"""Expired ownership recovery through the production Store and real PostgreSQL."""

import asyncio
from uuid import uuid4

import psycopg

from queuekit.models import Submission
from queuekit.persistence import Store


async def expire(job_id):
    async with await psycopg.AsyncConnection.connect() as conn:
        await conn.execute(
            "UPDATE jobs SET lease_expires_at=clock_timestamp() WHERE id=%s", (job_id,)
        )


def test_expiry_preserves_charged_attempt_and_schedules_default_backoff(isolated_database):
    async def scenario():
        store = Store()
        job, _ = await store.submit(
            Submission.model_validate(
                {
                    "type": "email",
                    "priority": 3,
                    "payload": {"to": "a@example.com", "subject": "Recovery", "body": ""},
                }
            ),
            "recover-key",
        )
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        claimed = await store.claim(job.id, worker, token)
        await expire(job.id)
        candidates = await store.expired_claims()
        assert candidates == [{"id": job.id, "ownership_token": token}]
        assert await store.recover(job.id, token)
        current = await store.get(job.id)
        history = await store.inspect(job.id)
        attempt = history["attempts"][0]
        assert (current.status, current.attempts, current.retry_cycle) == ("scheduled", 1, 1)
        assert current.started_at == claimed.job.started_at
        assert current.finished_at is current.result is None
        assert current.priority == 3 and current.payload == job.payload
        assert (
            current.error
            == attempt["error"]
            == {
                "code": "lease_expired",
                "message": "Worker lease expired.",
            }
        )
        assert attempt["outcome"] == "lease_expired"
        assert (current.available_at - attempt["outcome_recorded_at"]).total_seconds() == 30
        assert len(history["intents"]) == 1
        assert not await store.recover(job.id, token)
        assert await store.inspect(job.id) == history
        assert await store.submit(
            Submission.model_validate(
                {
                    "type": "email",
                    "priority": 3,
                    "payload": job.payload,
                }
            ),
            "recover-key",
        ) == (current, False)

    asyncio.run(scenario())


def test_recovery_exhausts_without_refunds_and_rejects_every_old_owner_write(isolated_database):
    async def scenario():
        store = Store()
        body = Submission.model_validate(
            {
                "type": "email",
                "payload": {"to": "a@example.com", "subject": "Recovery", "body": ""},
            }
        )
        job, _ = await store.submit(body)
        worker = uuid4()
        await store.register_worker(worker)
        old_tokens = []
        for number, delay in ((1, 30), (2, 60), (3, None)):
            token = uuid4()
            assert (await store.claim(job.id, worker, token)).kind == "owned"
            await expire(job.id)
            assert await store.renew(job.id, token) is None
            # Stale scan from a prior attempt cannot act on this expired later claim.
            for old in old_tokens:
                assert not await store.recover(job.id, old)
            results = await asyncio.gather(*(store.recover(job.id, token) for _ in range(4)))
            assert results.count(True) == 1
            assert not await store.complete(job.id, token, {"message_id": "late"})
            assert not await store.fail(job.id, token, {"code": "late"})
            assert await store.renew(job.id, token) is None
            current = await store.get(job.id)
            snapshot = await store.inspect(job.id)
            assert current.attempts == number
            assert len(snapshot["attempts"]) == len(snapshot["intents"]) == number
            recorded = snapshot["attempts"][-1]["outcome_recorded_at"]
            if delay:
                assert (current.available_at - recorded).total_seconds() == delay
                async with await psycopg.AsyncConnection.connect() as conn:
                    await conn.execute(
                        "UPDATE jobs SET available_at=clock_timestamp() WHERE id=%s", (job.id,)
                    )
                assert await store.promote_due() == 1
            else:
                assert current.status == "failed" and current.finished_at == recorded
                assert await store.promote_due() == 0
                assert (await store.claim(job.id, worker, uuid4())).kind == "failed"
            old_tokens.append(token)
        retried = await store.retry(job.id, 1)
        assert (retried.retry_cycle, retried.attempts) == (2, 0)
        assert len((await store.inspect(job.id))["attempts"]) == 3

    asyncio.run(scenario())


def test_recovery_rechecks_after_lock_and_rolls_back_inconsistent_history(isolated_database):
    import pytest

    async def scenario():
        store = Store()
        worker = uuid4()
        await store.register_worker(worker)
        body = Submission.model_validate(
            {
                "type": "email",
                "payload": {"to": "a@example.com", "subject": "Recovery", "body": ""},
            }
        )
        for winner in ("renew", "complete", "fail"):
            job, _ = await store.submit(body)
            token = uuid4()
            await store.claim(job.id, worker, token)
            # A scan is not authorization, even if its owner later expires.
            if winner == "renew":
                assert await store.renew(job.id, token)
            elif winner == "complete":
                assert await store.complete(job.id, token, {"message_id": "winner"})
            else:
                assert await store.fail(job.id, token, {"code": "winner"})
            before = await store.get(job.id)
            assert not await store.recover(job.id, token)
            assert await store.get(job.id) == before
        for mismatch in (False, True):
            job, _ = await store.submit(body)
            token = uuid4()
            await store.claim(job.id, worker, token)
            await expire(job.id)
            async with await psycopg.AsyncConnection.connect() as conn:
                if mismatch:
                    await conn.execute(
                        "UPDATE job_attempts SET attempt_number=2 WHERE ownership_token=%s",
                        (token,),
                    )
                else:
                    await conn.execute(
                        "DELETE FROM job_attempts WHERE ownership_token=%s", (token,)
                    )
            before = await store.get(job.id)
            with pytest.raises(RuntimeError, match="unresolved matching attempt"):
                await store.recover(job.id, token)
            assert await store.get(job.id) == before

    asyncio.run(scenario())


def test_recovery_waits_for_locked_winners_and_samples_time_after_lock(isolated_database):
    async def scenario():
        store = Store()
        worker = uuid4()
        await store.register_worker(worker)
        body = Submission.model_validate(
            {
                "type": "email",
                "payload": {"to": "a@example.com", "subject": "Race", "body": ""},
            }
        )
        for renewed in (False, True):
            job, _ = await store.submit(body)
            token = uuid4()
            await store.claim(job.id, worker, token)
            async with await psycopg.AsyncConnection.connect() as conn:
                await conn.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job.id,))
                await conn.execute(
                    "UPDATE jobs SET lease_expires_at=clock_timestamp()+interval '0.05 seconds' "
                    "WHERE id=%s",
                    (job.id,),
                )
                recovery = asyncio.create_task(store.recover(job.id, token))
                # Observe the actual row-lock wait, rather than guessing a winner.
                async with await psycopg.AsyncConnection.connect(autocommit=True) as observer:
                    async with asyncio.timeout(2):
                        while True:
                            blocked = await (
                                await observer.execute(
                                    "SELECT 1 FROM pg_stat_activity "
                                    "WHERE %s=ANY(pg_blocking_pids(pid))",
                                    (conn.info.backend_pid,),
                                )
                            ).fetchone()
                            if blocked:
                                break
                            await asyncio.sleep(0.01)
                await asyncio.sleep(0.08)
                if renewed:
                    await conn.execute(
                        "UPDATE jobs SET lease_expires_at=clock_timestamp()+interval '30 seconds' "
                        "WHERE id=%s",
                        (job.id,),
                    )
            assert await recovery is not renewed
            assert (await store.get(job.id)).status == ("processing" if renewed else "scheduled")

    asyncio.run(scenario())

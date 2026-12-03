"""Uncertain COMMIT with an original transaction still in flight on the real server."""

import asyncio
from uuid import uuid4

import psycopg
import pytest
from faults import commit_fault

from queuekit.models import Submission
from queuekit.persistence import Store


def email():
    return Submission.model_validate(
        {
            "type": "email",
            "payload": {"to": "user@example.com", "subject": "Commit ambiguity", "body": ""},
        }
    )


def test_claim_reconciliation_waits_for_original_uncertain_commit():
    async def scenario():
        store = Store()
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        async with commit_fault(token) as (dsn, forwarded, controller, lock_id, finished):
            ambiguous = Store(conninfo=dsn)
            original = asyncio.create_task(ambiguous.claim(job.id, worker, token))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            # Server is still blocked inside COMMIT. A plain SELECT could see pending.
            verification = asyncio.create_task(store.reconcile_claim(job.id, token))
            await asyncio.sleep(0.15)
            assert not verification.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            claim = await asyncio.wait_for(verification, 3)
            assert claim.kind == "owned" and claim.token == token
            assert claim.job.attempts == 1
            await asyncio.wait_for(finished.wait(), 3)
        assert len((await store.inspect(job.id))["attempts"]) == 1

    asyncio.run(scenario())


def test_completion_reconciliation_waits_and_preserves_original_result():
    async def scenario():
        store = Store()
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        async with commit_fault(token, "UPDATE") as (dsn, forwarded, controller, lock_id, finished):
            ambiguous = Store(conninfo=dsn)
            original = asyncio.create_task(
                ambiguous.complete(job.id, token, {"message_id": "once"})
            )
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            verification = asyncio.create_task(store.reconcile_completion(job.id, token))
            await asyncio.sleep(0.15)
            assert not verification.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            assert await asyncio.wait_for(verification, 3) == "completed"
            await asyncio.wait_for(finished.wait(), 3)
        assert (await store.get(job.id)).result == {"message_id": "once"}
        assert (await store.inspect(job.id))["attempts"][0]["outcome"] == "completed"

    asyncio.run(scenario())


def test_uncertain_submission_replay_waits_for_commit_and_creates_no_second_intent():
    async def scenario():
        store = Store()
        key = str(uuid4())
        async with commit_fault(key, table="jobs", field="idempotency_key") as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            ambiguous = Store(conninfo=dsn)
            original = asyncio.create_task(ambiguous.submit(email(), key))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            replay = asyncio.create_task(store.submit(email(), key))
            await asyncio.sleep(0.15)
            assert not replay.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            job, created = await asyncio.wait_for(replay, 3)
            assert created is False
            await asyncio.wait_for(finished.wait(), 3)
        assert (await store.get(job.id)).status == "pending"
        assert len((await store.inspect(job.id))["intents"]) == 1

    asyncio.run(scenario())

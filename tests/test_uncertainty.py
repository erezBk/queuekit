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


def test_failure_reconciliation_serializes_with_uncertain_commit_then_uses_history():
    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(max_attempts=1))
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        error = {"code": "simulated_failure", "message": "Mock webhook failed."}
        async with commit_fault(token, "UPDATE") as (dsn, forwarded, controller, lock_id, finished):
            original = asyncio.create_task(Store(store.settings, dsn).fail(job.id, token, error))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            verification = asyncio.create_task(store.reconcile_failure(job.id, token))
            await asyncio.sleep(0.15)
            assert not verification.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            assert await asyncio.wait_for(verification, 3) == "failed"
            await asyncio.wait_for(finished.wait(), 3)
        await store.retry(job.id, 1)
        assert await store.reconcile_failure(job.id, token) == "failed"
        assert len((await store.inspect(job.id))["attempts"]) == 1

    asyncio.run(scenario())


def test_scheduler_commit_loss_rescan_never_duplicates_intent():
    from datetime import UTC, datetime, timedelta

    async def scenario():
        store = Store()
        body = email().model_copy(update={"scheduled_at": datetime.now(UTC) + timedelta(seconds=1)})
        job, _ = await store.submit(body)
        await asyncio.sleep(1.1)
        async with commit_fault(job.id, "UPDATE", "jobs", "id") as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            original = asyncio.create_task(Store(conninfo=dsn).promote_due())
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            # SKIP LOCKED rescan may skip in-flight rows, but cannot create another intent.
            await store.promote_due()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            await asyncio.wait_for(finished.wait(), 3)
        await store.promote_due()
        assert (await store.get(job.id)).status == "pending"
        assert len((await store.inspect(job.id))["intents"]) == 1

    asyncio.run(scenario())


def test_manual_retry_commit_loss_retains_original_cycle_and_conflicts_after_commit():
    from queuekit.config import Settings
    from queuekit.models import Rejection

    async def scenario():
        store = Store(Settings(max_attempts=1))
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        await store.fail(job.id, token, {"code": "test", "message": "Controlled failure."})
        async with commit_fault(job.id, "UPDATE", "jobs", "id") as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            original = asyncio.create_task(Store(conninfo=dsn).retry(job.id, 1))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            repeat = asyncio.create_task(store.retry(job.id, 1))
            await asyncio.sleep(0.15)
            assert not repeat.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            with pytest.raises(Rejection) as conflict:
                await asyncio.wait_for(repeat, 3)
            assert conflict.value.code == "retry_conflict"
            await asyncio.wait_for(finished.wait(), 3)
        assert (await store.get(job.id)).retry_cycle == 2
        assert len((await store.inspect(job.id))["intents"]) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["failure", "scheduler", "retry"])
def test_uncertain_rolled_back_mutations_can_resume_without_duplicate_effects(operation):
    from datetime import UTC, datetime, timedelta

    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(max_attempts=1))
        body = email()
        if operation == "scheduler":
            body = body.model_copy(
                update={"scheduled_at": datetime.now(UTC) + timedelta(seconds=1)}
            )
        job, _ = await store.submit(body)
        worker, token = uuid4(), uuid4()
        error = {"code": "test", "message": "Controlled failure."}
        if operation != "scheduler":
            await store.register_worker(worker)
            await store.claim(job.id, worker, token)
            if operation == "retry":
                await store.fail(job.id, token, error)
        else:
            await asyncio.sleep(1.1)
        table, field, value = (
            ("job_attempts", "ownership_token", token)
            if operation == "failure"
            else (
                "jobs",
                "id",
                job.id,
            )
        )
        async with commit_fault(value, "UPDATE", table, field, rollback=True) as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            ambiguous = Store(store.settings, dsn)
            if operation == "failure":
                mutation = ambiguous.fail(job.id, token, error)
            elif operation == "scheduler":
                mutation = ambiguous.promote_due()
            else:
                mutation = ambiguous.retry(job.id, 1)
            original = asyncio.create_task(mutation)
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            await asyncio.wait_for(finished.wait(), 3)
        if operation == "failure":
            assert await store.reconcile_failure(job.id, token) == "owned"
            assert await store.fail(job.id, token, error)
            assert len((await store.inspect(job.id))["attempts"]) == 1
        elif operation == "scheduler":
            assert (await store.get(job.id)).status == "scheduled"
            await store.promote_due()
            assert len((await store.inspect(job.id))["intents"]) == 1
        else:
            assert (await store.get(job.id)).retry_cycle == 1
            assert (await store.retry(job.id, 1)).retry_cycle == 2
            assert len((await store.inspect(job.id))["intents"]) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("rollback", [False, True])
@pytest.mark.parametrize("operation", ["renew", "recover"])
def test_renewal_and_recovery_serialize_with_original_uncertain_commit(
    isolated_database, rollback, operation
):
    from test_recovery import expire

    async def scenario():
        store = Store()
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        if operation == "recover":
            await expire(job.id)
        table, field, value = (
            ("jobs", "id", job.id)
            if operation == "renew"
            else ("job_attempts", "ownership_token", token)
        )
        async with commit_fault(value, "UPDATE", table, field, rollback=rollback) as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            ambiguous = Store(conninfo=dsn)
            original = asyncio.create_task(getattr(ambiguous, operation)(job.id, token))
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await original
            # Inspection must wait for the original COMMIT, even on another connection.
            verification = asyncio.create_task(store.reconcile_claim(job.id, token))
            await asyncio.sleep(0.15)
            assert not verification.done()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            result = await asyncio.wait_for(verification, 3)
            await asyncio.wait_for(finished.wait(), 3)
            if operation == "renew":
                assert result.kind == "owned" and result.ttl > 0
            else:
                assert result.kind == ("expired" if rollback else "scheduled")
        if operation == "recover":
            assert await store.recover(job.id, token) is rollback
            snapshot = await store.inspect(job.id)
            assert snapshot["attempts"][0]["outcome"] == "lease_expired"
            assert len(snapshot["intents"]) == 1
            before = await store.get(job.id)
            assert not await store.recover(job.id, token)
            assert await store.get(job.id) == before

    asyncio.run(scenario())

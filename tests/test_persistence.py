"""Lifecycle behavior at the production persistence interface, with real PostgreSQL."""

import asyncio
from uuid import uuid4

from queuekit.models import Submission
from queuekit.persistence import Store


def email(subject="Hello"):
    return Submission.model_validate(
        {"type": "email", "payload": {"to": "user@example.com", "subject": subject, "body": ""}}
    )


def test_submission_is_retrievable_with_one_durable_intent():
    async def scenario():
        store = Store()
        job, created = await store.submit(email(), str(uuid4()))
        assert created is True
        assert await store.get(job.id) == job
        assert (job.status, job.attempts, job.max_attempts, job.retry_cycle) == ("pending", 0, 3, 1)
        assert job.result is None and job.progress is None
        snapshot = await store.inspect(job.id)
        assert len(snapshot["intents"]) == 1
        assert snapshot["intents"][0]["published_at"] is None
        assert snapshot["attempts"] == []

    asyncio.run(scenario())


def test_concurrent_keys_arbitrate_one_job_and_conflicting_input():
    async def scenario():
        store = Store()
        key = str(uuid4())
        results = await asyncio.gather(*(store.submit(email(), key) for _ in range(12)))
        assert sum(created for _, created in results) == 1
        assert len({job.id for job, _ in results}) == 1
        snapshot = await store.inspect(results[0][0].id)
        assert len(snapshot["intents"]) == 1
        from queuekit.models import Rejection

        try:
            await store.submit(email("Different"), key)
        except Rejection as exc:
            assert (exc.status, exc.code) == (409, "idempotency_conflict")
        else:
            raise AssertionError("Conflicting key was accepted")
        independent = await asyncio.gather(store.submit(email()), store.submit(email()))
        assert independent[0][0].id != independent[1][0].id

    asyncio.run(scenario())


def test_concurrent_claim_has_one_owner_and_completion_finalizes_its_attempt():
    async def scenario():
        store = Store()
        job, _ = await store.submit(email())
        workers = [uuid4(), uuid4()]
        for worker in workers:
            await store.register_worker(worker)
        tokens = [uuid4(), uuid4()]
        claims = await asyncio.gather(
            *(
                store.claim(job.id, worker, token)
                for worker, token in zip(workers, tokens, strict=True)
            )
        )
        assert sorted(claim.kind for claim in claims) == ["owned", "processing"]
        owner = next(claim for claim in claims if claim.kind == "owned")
        assert owner.job.attempts == 1 and owner.ttl > 0
        wrong = uuid4()
        assert await store.renew(job.id, wrong) is None
        assert await store.complete(job.id, wrong, {"message_id": "wrong"}) is False
        assert await store.renew(job.id, owner.token) > 0
        assert await store.complete(job.id, owner.token, {"message_id": "mock-email-test"}) is True
        assert await store.reconcile_completion(job.id, owner.token) == "completed"
        completed = await store.get(job.id)
        assert completed.status == "completed"
        assert completed.result == {"message_id": "mock-email-test"}
        assert completed.started_at is not None and completed.finished_at is not None
        assert await store.renew(job.id, owner.token) is None
        snapshot = await store.inspect(job.id)
        assert len(snapshot["attempts"]) == 1
        assert snapshot["attempts"][0]["outcome"] == "completed"
        assert snapshot["attempts"][0]["outcome_recorded_at"] == completed.finished_at

    asyncio.run(scenario())


def test_expired_owner_cannot_renew_finalize_or_consume_another_attempt():
    from queuekit.config import Settings

    async def scenario():
        store = Store(
            Settings(lease_seconds=0.6, heartbeat_seconds=0.15, lease_margin=0.1, db_timeout=0.2)
        )
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        assert (await store.claim(job.id, worker, token)).kind == "owned"
        await asyncio.sleep(0.7)
        assert (await store.reconcile_claim(job.id, token)).kind == "expired"
        assert await store.renew(job.id, token) is None
        assert await store.complete(job.id, token, {"message_id": "late"}) is False
        assert (await store.claim(job.id, worker, uuid4())).kind == "processing"
        assert (await store.get(job.id)).attempts == 1
        snapshot = await store.inspect(job.id)
        assert len(snapshot["attempts"]) == 1
        assert snapshot["attempts"][0]["outcome"] is None

    asyncio.run(scenario())


def test_rolled_back_claim_does_not_consume_budget_or_install_ownership():
    import psycopg
    import pytest

    async def scenario():
        store = Store()
        job, _ = await store.submit(email())
        # Fault control: a nonexistent worker violates the historical identity FK.
        token = uuid4()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            await store.claim(job.id, uuid4(), token)
        current = await store.get(job.id)
        assert (current.status, current.attempts, current.started_at) == ("pending", 0, None)
        assert (await store.reconcile_claim(job.id, token)).kind == "pending"
        assert (await store.inspect(job.id))["attempts"] == []

    asyncio.run(scenario())


def test_outbox_orders_full_candidates_before_batch_limit():
    async def scenario():
        store = Store()
        previous = await store.pending_intents(10000)
        low, _ = await store.submit(email())
        high_input = email().model_copy(update={"priority": 3})
        high, _ = await store.submit(high_input)
        selected = await store.pending_intents(len(previous) + 1)
        ids = [intent["job_id"] for intent in selected]
        assert high.id in ids
        assert low.id not in ids
        priorities = [intent["priority"] for intent in selected]
        assert priorities == sorted(priorities, reverse=True)

    asyncio.run(scenario())


def test_renewal_samples_wall_clock_after_waiting_for_the_job_lock():
    import psycopg

    from queuekit.config import Settings

    async def scenario():
        store = Store(
            Settings(lease_seconds=0.6, heartbeat_seconds=0.15, lease_margin=0.1, db_timeout=0.2)
        )
        job, _ = await store.submit(email())
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        async with await psycopg.AsyncConnection.connect() as controller:
            await controller.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job.id,))
            await controller.execute(
                "UPDATE jobs SET lease_expires_at=clock_timestamp()+interval '0.05 seconds' "
                "WHERE id=%s",
                (job.id,),
            )
            renewal = asyncio.create_task(store.renew(job.id, token))
            await asyncio.sleep(0.1)
            assert not renewal.done()
        assert await renewal is None
        assert (await store.reconcile_claim(job.id, token)).kind == "expired"

    asyncio.run(scenario())


def test_pending_establishes_eligibility_and_nonpending_dispositions_charge_no_attempt():
    import psycopg

    async def scenario():
        store = Store()
        worker = uuid4()
        await store.register_worker(worker)
        immediate, _ = await store.submit(email())
        scheduled, _ = await store.submit(email())
        cancelled, _ = await store.submit(email())
        # Controls establish states/times supplied by later lifecycle writers.
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute(
                "UPDATE jobs SET available_at=clock_timestamp()+interval '1 day' WHERE id=%s",
                (immediate.id,),
            )
            await control.execute("UPDATE jobs SET status='scheduled' WHERE id=%s", (scheduled.id,))
            await control.execute(
                "UPDATE jobs SET status='cancelled',finished_at=clock_timestamp() WHERE id=%s",
                (cancelled.id,),
            )
        assert (await store.claim(immediate.id, worker, uuid4())).kind == "owned"
        for job_id, kind in (
            (scheduled.id, "scheduled"),
            (cancelled.id, "cancelled"),
            (uuid4(), "missing"),
        ):
            assert (await store.claim(job_id, worker, uuid4())).kind == kind
            assert (await store.inspect(job_id))["attempts"] == []

    asyncio.run(scenario())


def test_job_and_initial_intent_roll_back_together_when_intent_creation_fails():
    import psycopg
    import pytest
    from psycopg import sql

    async def scenario():
        store = Store()
        key = str(uuid4())
        name = sql.Identifier(f"reject_intent_{uuid4().hex}")
        async with await psycopg.AsyncConnection.connect(autocommit=True) as control:
            await control.execute(
                sql.SQL("""
                CREATE FUNCTION {}() RETURNS trigger LANGUAGE plpgsql AS $fn$
                BEGIN
                    IF EXISTS (SELECT 1 FROM jobs WHERE id=NEW.job_id AND idempotency_key={}) THEN
                        RAISE EXCEPTION 'controlled intent failure';
                    END IF;
                    RETURN NEW;
                END $fn$
            """).format(name, sql.Literal(key))
            )
            await control.execute(
                sql.SQL("""
                CREATE TRIGGER {} BEFORE INSERT ON outbox
                FOR EACH ROW EXECUTE FUNCTION {}()
            """).format(name, name)
            )
            try:
                with pytest.raises(psycopg.errors.RaiseException):
                    await store.submit(email(), key)
            finally:
                await control.execute(sql.SQL("DROP TRIGGER {} ON outbox").format(name))
                await control.execute(sql.SQL("DROP FUNCTION {}()").format(name))
        job, created = await store.submit(email(), key)
        assert created is True  # No retained job/key from the failed transaction.
        assert len((await store.inspect(job.id))["intents"]) == 1
        assert (await store.get(job.id)).attempts == 0

    asyncio.run(scenario())

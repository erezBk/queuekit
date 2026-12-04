"""Scheduling through the production Store and real PostgreSQL."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from queuekit.models import Submission
from queuekit.persistence import Store


@pytest.mark.parametrize("kind", ["email", "webhook"])
def test_future_submission_waits_then_concurrent_promotions_create_one_intent(kind):
    async def scenario():
        store = Store()
        key = str(uuid4())
        body = Submission.model_validate(
            {
                "type": kind,
                "payload": (
                    {"to": "user@example.com", "subject": "Later", "body": ""}
                    if kind == "email"
                    else {"url": "https://example.com", "data": {}}
                ),
                "scheduled_at": datetime.now(UTC) + timedelta(seconds=2),
            }
        )
        job, created = await store.submit(body, key)
        assert created and job.status == "scheduled" and job.attempts == 0
        assert (await store.inspect(job.id))["intents"] == []
        await store.promote_due()
        assert (await store.get(job.id)).status == "scheduled"
        await asyncio.sleep(2.1)
        await asyncio.gather(*(store.promote_due() for _ in range(4)))
        current = await store.get(job.id)
        assert (current.status, current.attempts, current.started_at, current.finished_at) == (
            "pending",
            0,
            None,
            None,
        )
        assert len((await store.inspect(job.id))["intents"]) == 1
        assert await store.submit(body, key) == (current, False)

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["scheduler", "retry"])
def test_transition_and_intent_roll_back_together(operation):
    import psycopg
    from psycopg import sql

    from queuekit.config import Settings

    async def scenario():
        store = Store(Settings(max_attempts=1))
        body = Submission.model_validate(
            {
                "type": "email",
                "payload": {"to": "user@example.com", "subject": "Atomic", "body": ""},
                "scheduled_at": datetime.now(UTC) + timedelta(seconds=1)
                if operation == "scheduler"
                else None,
            }
        )
        job, _ = await store.submit(body)
        if operation == "scheduler":
            await asyncio.sleep(1.1)
        else:
            worker, token = uuid4(), uuid4()
            await store.register_worker(worker)
            await store.claim(job.id, worker, token)
            await store.fail(job.id, token, {"code": "test", "message": "Controlled failure."})
        before = await store.get(job.id)
        snapshot = await store.inspect(job.id)
        name = sql.Identifier(f"reject_intent_{uuid4().hex}")
        async with await psycopg.AsyncConnection.connect(autocommit=True) as control:
            await control.execute(
                sql.SQL("""
                CREATE FUNCTION {}() RETURNS trigger LANGUAGE plpgsql AS $fn$
                BEGIN
                    IF NEW.job_id={} THEN RAISE EXCEPTION 'controlled intent failure'; END IF;
                    RETURN NEW;
                END $fn$
            """).format(name, sql.Literal(job.id))
            )
            await control.execute(
                sql.SQL("""
                CREATE TRIGGER {} BEFORE INSERT ON outbox
                FOR EACH ROW EXECUTE FUNCTION {}()
            """).format(name, name)
            )
            try:
                with pytest.raises(psycopg.errors.RaiseException):
                    if operation == "scheduler":
                        await store.promote_due()
                    else:
                        await store.retry(job.id, 1)
            finally:
                await control.execute(sql.SQL("DROP TRIGGER {} ON outbox").format(name))
                await control.execute(sql.SQL("DROP FUNCTION {}()").format(name))
        assert await store.get(job.id) == before
        assert await store.inspect(job.id) == snapshot

    asyncio.run(scenario())

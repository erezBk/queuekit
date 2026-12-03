"""Inspection and cancellation through real HTTP and PostgreSQL Store seams."""

import asyncio
import os
from uuid import UUID, uuid4

import psycopg
import pytest
from test_http import EMAIL, request, running_api


def test_listing_returns_full_jobs_and_default_page(isolated_database):
    with running_api() as api:
        assert request(api, "/jobs")[:2] == (
            200,
            {"items": [], "limit": 20, "offset": 0, "next_offset": None},
        )
        _, first, _ = request(api, "/jobs", dict(EMAIL, priority=3))
        _, second, _ = request(api, "/jobs", EMAIL)
        assert request(api, "/jobs")[:2] == (
            200,
            {"items": [second, first], "limit": 20, "offset": 0, "next_offset": None},
        )


def test_filters_pagination_ties_and_query_validation(isolated_database):
    with running_api() as api:
        jobs = [request(api, "/jobs", dict(EMAIL, priority=p))[1] for p in (3, 1, 2)]
        scheduled = request(api, "/jobs", dict(EMAIL, scheduled_at="2099-01-01T00:00:00Z"))[1]
        with psycopg.connect() as control:
            control.execute("UPDATE jobs SET created_at='2026-01-01T00:00:00Z'")
        ordered = sorted(jobs + [scheduled], key=lambda j: j["id"], reverse=True)
        first = request(api, "/jobs?limit=2&offset=0")[1]
        assert [j["id"] for j in first["items"]] == [j["id"] for j in ordered[:2]]
        assert (first["limit"], first["offset"], first["next_offset"]) == (2, 0, 2)
        last = request(api, "/jobs?limit=2&offset=2")[1]
        assert [j["id"] for j in last["items"]] == [j["id"] for j in ordered[2:]]
        assert last["next_offset"] is None
        assert request(api, "/jobs?offset=4")[1]["items"] == []
        page = request(api, "/jobs?status=scheduled&type=email&limit=1")[1]
        assert [j["id"] for j in page["items"]] == [scheduled["id"]]
        for kind in ("report", "batch", "webhook"):
            assert request(api, f"/jobs?type={kind}")[:2] == (
                200,
                {"items": [], "limit": 20, "offset": 0, "next_offset": None},
            )
        for state in ("processing", "completed", "failed", "cancelled"):
            assert request(api, f"/jobs?status={state}")[0] == 200
        assert request(api, "/jobs?limit=100")[0] == 200
        for query in (
            "limit=0",
            "limit=101",
            "offset=-1",
            "limit=1.0",
            "limit=true",
            "limit=",
            "offset=NaN",
            "status=unknown",
            "type=unknown",
            "extra=x",
            "limit=2&limit=2",
            "status=pending&status=scheduled",
            "type=email&type=webhook",
            "offset=0&offset=1",
            "limit=1_0",
            "limit=%D9%A2",
            "offset=" + "9" * 5000,
        ):
            status, response, _ = request(api, f"/jobs?{query}")
            assert (status, response["error"]["code"]) == (422, "validation_error"), query
            assert response["error"]["details"]["issues"]


def test_cancel_preserves_job_and_history_and_replays_key(isolated_database):
    from queuekit.models import Submission
    from queuekit.persistence import Store

    with running_api() as api:
        key = str(uuid4())
        _, pending, _ = request(api, "/jobs", EMAIL, key)
        _, scheduled, _ = request(api, "/jobs", dict(EMAIL, scheduled_at="2099-01-01T00:00:00Z"))
        for original in (pending, scheduled):
            route = f"/jobs/{original['id']}/cancel"
            status, cancelled, _ = request(api, route, raw=b"")
            assert status == 200 and cancelled["status"] == "cancelled"
            assert cancelled["finished_at"]
            assert cancelled == dict(
                original, status="cancelled", finished_at=cancelled["finished_at"]
            )
            assert request(api, route, raw=b"")[:2] == (200, cancelled)
            assert request(api, f"/jobs/{original['id']}")[:2] == (200, cancelled)
            assert (
                request(api, f"/jobs/{original['id']}/retry", {"expected_retry_cycle": 1})[0] == 409
            )
            for raw in (b"{}", b"null", b" ", b"garbage"):
                assert request(api, route, raw=raw)[0] == 422
        current = request(api, f"/jobs/{pending['id']}")[1]
        assert request(api, "/jobs", EMAIL, key)[:2] == (200, current)
        assert request(api, "/jobs", dict(EMAIL, priority=3), key)[0] == 409
        assert request(api, f"/jobs/{uuid4()}/cancel", raw=b"")[0] == 404
        assert request(api, "/jobs/invalid/cancel", raw=b"")[0] == 422

    async def verify():
        store = Store()
        for original in (pending, scheduled):
            snapshot = await store.inspect(original["id"])
            assert snapshot["attempts"] == []
            assert len(snapshot["intents"]) == (1 if original == pending else 0)
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        job, _ = await store.submit(Submission.model_validate(EMAIL))
        assert (await store.claim(job.id, worker, token)).kind == "owned"
        with running_api() as api:
            assert request(api, f"/jobs/{job.id}/cancel", raw=b"")[0] == 409
        assert await store.complete(job.id, token, {"message_id": "done"})
        with running_api() as api:
            assert request(api, f"/jobs/{job.id}/cancel", raw=b"")[0] == 409

        from queuekit.config import Settings

        exhausted_store = Store(Settings(max_attempts=1))
        failed, _ = await exhausted_store.submit(Submission.model_validate(EMAIL))
        token = uuid4()
        await exhausted_store.claim(failed.id, worker, token)
        await exhausted_store.fail(failed.id, token, {"code": "test", "message": "Exhausted"})
        before = await exhausted_store.get(failed.id)
        history = await exhausted_store.inspect(failed.id)
        with running_api() as api:
            assert request(api, f"/jobs/{failed.id}/cancel", raw=b"")[0] == 409
        assert await exhausted_store.get(failed.id) == before
        assert await exhausted_store.inspect(failed.id) == history

    asyncio.run(verify())


async def waiting_on_lock():
    """Observe a real blocked transaction, rather than infer contention from a sleep."""
    async with await psycopg.AsyncConnection.connect(autocommit=True) as observer:
        async with asyncio.timeout(2):
            while True:
                row = await (
                    await observer.execute(
                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                        "WHERE datname=current_database() "
                        "AND cardinality(pg_blocking_pids(pid))>0)"
                    )
                ).fetchone()
                if row[0]:
                    return
                await asyncio.sleep(0.01)


def test_concurrent_cancels_preserve_retry_summary_history_and_checkpoint(isolated_database):
    from psycopg.types.json import Jsonb

    from queuekit.models import Rejection, Submission
    from queuekit.persistence import Store

    async def scenario():
        store = Store()
        job, _ = await store.submit(Submission.model_validate(EMAIL))
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(job.id, worker, token)
        await store.fail(job.id, token, {"code": "test", "message": "Previous failure"})
        # Future batch fixture validates checkpoint preservation without implementing spec 05.
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute(
                "UPDATE jobs SET type='batch',payload=%s,completed_item_count=1 WHERE id=%s",
                (Jsonb({"items": [1, 2]}), job.id),
            )
        before, history = await store.get(job.id), await store.inspect(job.id)
        results = await asyncio.gather(*(store.cancel(job.id) for _ in range(5)))
        current = await store.get(job.id)
        assert all(result == current for result in results)
        assert current == before.model_copy(
            update={"status": "cancelled", "finished_at": current.finished_at}
        )
        assert current.finished_at and current.progress["completed_items"] == 1
        assert await store.inspect(job.id) == history
        await store.promote_due()
        assert (await store.claim(job.id, worker, uuid4())).kind == "cancelled"
        assert await store.get(job.id) == current
        with pytest.raises(Rejection) as conflict:
            await store.retry(job.id, 1)
        assert conflict.value.code == "retry_conflict"

    asyncio.run(scenario())


@pytest.mark.parametrize("winner", ["cancel", "cancel_scheduled", "claim", "scheduler"])
def test_cancel_serializes_with_claim_and_promotion(isolated_database, winner):
    from faults import commit_fault

    from queuekit.models import Rejection, Submission
    from queuekit.persistence import Store

    async def scenario():
        store = Store()
        body = (
            dict(EMAIL, scheduled_at="2099-01-01T00:00:00Z")
            if winner in ("scheduler", "cancel_scheduled")
            else EMAIL
        )
        job, _ = await store.submit(Submission.model_validate(body))
        if winner in ("scheduler", "cancel_scheduled"):
            async with await psycopg.AsyncConnection.connect() as control:
                await control.execute(
                    "UPDATE jobs SET available_at=clock_timestamp() WHERE id=%s", (job.id,)
                )
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        async with commit_fault(job.id, "UPDATE", "jobs", "id") as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            first_store = Store(conninfo=dsn)
            mutation = (
                first_store.cancel(job.id)
                if winner.startswith("cancel")
                else first_store.claim(job.id, worker, token)
                if winner == "claim"
                else first_store.promote_due()
            )
            first = asyncio.create_task(mutation)
            await asyncio.wait_for(forwarded.wait(), 3)
            with pytest.raises(psycopg.OperationalError):
                await first
            if winner.startswith("cancel"):
                second = asyncio.create_task(store.claim(job.id, worker, token))
                assert await store.promote_due() == 0
            else:
                second = asyncio.create_task(store.cancel(job.id))
            await waiting_on_lock()
            await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
            await asyncio.wait_for(finished.wait(), 3)
            if winner == "claim":
                with pytest.raises(Rejection) as conflict:
                    await asyncio.wait_for(second, 3)
                assert conflict.value.code == "job_not_cancellable"
                assert (await store.get(job.id)).status == "processing"
                assert len((await store.inspect(job.id))["attempts"]) == 1
            else:
                result = await asyncio.wait_for(second, 3)
                assert (
                    result.kind if winner.startswith("cancel") else result.status
                ) == "cancelled"
                assert (await store.inspect(job.id))["attempts"] == []
                assert (await store.get(job.id)).status == "cancelled"
        await store.promote_due()
        assert len((await store.inspect(job.id))["intents"]) == (
            0 if winner == "cancel_scheduled" else 1
        )

    asyncio.run(scenario())


@pytest.mark.parametrize("rollback", [False, True])
def test_cancel_commit_reply_loss_returns_safe_http_guidance(isolated_database, rollback):
    from faults import commit_fault
    from psycopg.conninfo import conninfo_to_dict

    from queuekit.models import Submission
    from queuekit.persistence import Store

    async def scenario():
        store = Store()
        job, _ = await store.submit(Submission.model_validate(EMAIL))
        before = await store.inspect(job.id)
        async with commit_fault(job.id, "UPDATE", "jobs", "id", rollback=rollback) as fault:
            dsn, forwarded, controller, lock_id, finished = fault
            options = conninfo_to_dict(dsn)
            env = dict(
                os.environ, PGHOST=options["host"], PGPORT=options["port"], PGSSLMODE="disable"
            )
            with running_api(env) as api:
                original = asyncio.create_task(
                    asyncio.to_thread(request, api, f"/jobs/{job.id}/cancel", raw=b"")
                )
                await asyncio.wait_for(forwarded.wait(), 3)
                status, response, _ = await asyncio.wait_for(original, 3)
                assert (status, response["error"]["code"]) == (503, "service_unavailable")
                message = response["error"]["message"]
                assert "Cancellation may have committed" in message and "GET" in message
                assert "resending cancel is safe" in message and "Idempotency-Key" not in message
                # A plain read still sees pending while the original COMMIT is in flight.
                assert (await store.get(job.id)).status == "pending"
                await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
                await asyncio.wait_for(finished.wait(), 3)
        current = await store.get(job.id)
        assert await store.inspect(job.id) == before
        if rollback:
            assert current == job
            worker = uuid4()
            await store.register_worker(worker)
            await store.claim(job.id, worker, uuid4())
            with running_api() as api:
                assert request(api, f"/jobs/{job.id}/cancel", raw=b"")[0] == 409
        else:
            assert current.status == "cancelled" and current.finished_at
            with running_api() as api:
                assert request(api, f"/jobs/{job.id}")[1] == current.model_dump(mode="json")
                assert request(api, f"/jobs/{job.id}/cancel", raw=b"")[1] == current.model_dump(
                    mode="json"
                )

    asyncio.run(scenario())


def test_cancel_samples_clock_after_lock_and_never_recovers_expired_processing(isolated_database):
    from queuekit.models import Rejection, Submission
    from queuekit.persistence import Store

    async def scenario():
        store = Store()
        job, _ = await store.submit(Submission.model_validate(EMAIL))
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job.id,))
            cancelling = asyncio.create_task(store.cancel(job.id))
            await waiting_on_lock()
            released_at = (await (await control.execute("SELECT clock_timestamp()")).fetchone())[0]
        cancelled = await asyncio.wait_for(cancelling, 3)
        assert cancelled.finished_at >= released_at
        other, _ = await store.submit(Submission.model_validate(EMAIL))
        worker = uuid4()
        await store.register_worker(worker)
        await store.claim(other.id, worker, uuid4())
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute(
                "UPDATE jobs SET lease_expires_at=clock_timestamp()-interval '1 second' "
                "WHERE id=%s",
                (other.id,),
            )
        before, history = await store.get(other.id), await store.inspect(other.id)
        with pytest.raises(Rejection) as conflict:
            await store.cancel(other.id)
        assert conflict.value.code == "job_not_cancellable"
        assert await store.get(other.id) == before and await store.inspect(other.id) == history

    asyncio.run(scenario())


def test_listing_and_cancel_persistence_outage_never_report_success():
    env = dict(os.environ, PGHOST="127.0.0.1", PGPORT="1", QUEUEKIT_DB_TIMEOUT="0.5")
    with running_api(env) as api:
        status, page, _ = request(api, "/jobs")
        assert (status, page["error"]["code"]) == (503, "service_unavailable")
        assert "items" not in page
        status, response, _ = request(api, f"/jobs/{uuid4()}/cancel", raw=b"")
        assert (status, response["error"]["code"]) == (503, "service_unavailable")
        assert "Cancellation may have committed" in response["error"]["message"]
        assert "Idempotency-Key" not in response["error"]["message"]


def test_cancel_due_initial_and_retry_jobs_prevents_promotion(isolated_database):
    from queuekit.models import Submission
    from queuekit.persistence import Store

    async def scenario():
        store = Store()
        future, _ = await store.submit(
            Submission.model_validate(dict(EMAIL, scheduled_at="2099-01-01T00:00:00Z"))
        )
        retry, _ = await store.submit(Submission.model_validate(EMAIL))
        worker, token = uuid4(), uuid4()
        await store.register_worker(worker)
        await store.claim(retry.id, worker, token)
        await store.fail(retry.id, token, {"code": "test", "message": "Retry wait"})
        for job in (future, retry):
            async with await psycopg.AsyncConnection.connect() as control:
                await control.execute(
                    "UPDATE jobs SET available_at=clock_timestamp() WHERE id=%s", (job.id,)
                )
            history = await store.inspect(job.id)
            cancelled = await store.cancel(job.id)
            assert await store.promote_due() == 0
            assert await store.get(job.id) == cancelled
            assert await store.inspect(job.id) == history

    asyncio.run(scenario())


def test_outbox_orders_all_candidates_with_stable_ties_before_limit(isolated_database):
    from queuekit.models import Submission
    from queuekit.persistence import Store

    async def scenario():
        store = Store()
        low, _ = await store.submit(Submission.model_validate(EMAIL))
        highs = [
            (await store.submit(Submission.model_validate(dict(EMAIL, priority=3))))[0]
            for _ in range(3)
        ]
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute("UPDATE outbox SET created_at='2026-01-01T00:00:00Z'")
            # Intent ID tie-break independent of job ID and publication order.
            for job, intent in zip(highs, (3, 2, 1), strict=True):
                await control.execute(
                    "UPDATE outbox SET id=%s WHERE job_id=%s", (str(UUID(int=intent)), job.id)
                )
            await control.execute(
                "UPDATE outbox SET created_at='2025-01-01T00:00:00Z' WHERE job_id=%s", (low.id,)
            )
        assert [row["job_id"] for row in await store.pending_intents(2)] == [
            highs[2].id,
            highs[1].id,
        ]
        async with await psycopg.AsyncConnection.connect() as control:
            await control.execute(
                "UPDATE outbox SET created_at='2025-06-01T00:00:00Z' WHERE job_id=%s",
                (highs[0].id,),
            )
        assert [row["job_id"] for row in await store.pending_intents(2)] == [
            highs[0].id,
            highs[2].id,
        ]

    asyncio.run(scenario())

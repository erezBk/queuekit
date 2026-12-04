"""New mock actions through real HTTP and separate role processes."""

import asyncio
import os
from uuid import uuid4

from test_http import request, running_api
from test_schedule_http import roles, wait_job

from queuekit.broker import Broker
from queuekit.config import Settings


def test_report_and_mixed_batch_complete_with_public_results(isolated_database):
    queue = f"queuekit.batch.{uuid4().hex}"
    env = dict(os.environ, QUEUEKIT_QUEUE=queue, QUEUEKIT_RETRY_INTERVAL=".05")
    try:
        with running_api(env) as api, roles(env, []) as children:
            for body in (
                {"type": "report", "payload": {"report_type": "sales", "parameters": {}}},
                {"type": "batch", "payload": {"items": [None, [1, {"x": False}], "x", "x"]}},
            ):
                key = str(uuid4())
                status, job, _ = request(api, "/jobs", body, key)
                assert status == 201
                done = wait_job(api, job["id"], lambda j: j["status"] == "completed", children)
                assert done["attempts"] == 1 and done["payload"] == body["payload"]
                if body["type"] == "report":
                    assert set(done["result"]) == {"file_url"}
                    assert done["result"]["file_url"].startswith(
                        "https://example.com/mock-reports/"
                    )
                    assert done["progress"] is None
                else:
                    assert done["result"] == {"total_items": 4, "processed_items": 4}
                    assert done["progress"] == {
                        "completed_items": 4,
                        "total_items": 4,
                        "percent": 100,
                    }
                assert request(api, "/jobs", body, key)[:2] == (200, done)
    finally:

        async def cleanup():
            async with Broker(Settings(queue=queue)) as broker:
                await broker.queue.delete(if_unused=False, if_empty=False)

        asyncio.run(cleanup())


def test_new_payload_validation_precedes_replay_and_order_is_input_identity(isolated_database):
    with running_api() as api:
        key = str(uuid4())
        body = {"type": "batch", "payload": {"items": [None, [1], None]}}
        status, job, _ = request(api, "/jobs", body, key)
        assert status == 201
        for payload in (
            {"items": []},
            {"items": list(range(11))},
            {"items": {}},
            {"items": [1], "extra": True},
        ):
            code, response, _ = request(api, "/jobs", dict(body, payload=payload), key)
            assert code == 422 and response["error"]["code"] == "validation_error"
        for changed in ([None, None, [1]], [None, [2], None]):
            assert request(api, "/jobs", dict(body, payload={"items": changed}), key)[0] == 409
        assert request(api, "/jobs", body, key)[:2] == (200, job)
        for payload in (
            {"report_type": "", "parameters": {}},
            {"report_type": "x", "parameters": []},
            {"report_type": "x", "parameters": {}, "extra": 1},
        ):
            code, response, _ = request(api, "/jobs", {"type": "report", "payload": payload}, key)
            assert code == 422 and response["error"]["code"] == "validation_error"
        for items in ([1], list(range(10))):
            assert request(api, "/jobs", dict(body, payload={"items": items}))[0] == 201


def test_future_report_and_ten_item_batch_wait_then_complete(isolated_database):
    from datetime import UTC, datetime, timedelta

    queue = f"queuekit.batch.{uuid4().hex}"
    env = dict(
        os.environ,
        QUEUEKIT_QUEUE=queue,
        QUEUEKIT_RETRY_INTERVAL=".05",
        QUEUEKIT_SCHEDULER_INTERVAL=".05",
    )
    try:
        with running_api(env) as api:
            jobs = []
            for body in (
                {"type": "report", "payload": {"report_type": "sales", "parameters": {}}},
                {"type": "batch", "payload": {"items": list(range(10))}},
            ):
                status, job, _ = request(
                    api,
                    "/jobs",
                    dict(body, scheduled_at=(datetime.now(UTC) + timedelta(seconds=2)).isoformat()),
                )
                assert status == 201 and job["status"] == "scheduled" and job["attempts"] == 0
                jobs.append(job)
            with roles(env, []) as children:
                for job in jobs:
                    done = wait_job(api, job["id"], lambda j: j["status"] == "completed", children)
                    assert done["attempts"] == 1
                    if job["type"] == "batch":
                        assert done["result"] == {"total_items": 10, "processed_items": 10}
    finally:

        async def cleanup():
            async with Broker(Settings(queue=queue)) as broker:
                await broker.queue.delete(if_unused=False, if_empty=False)

        asyncio.run(cleanup())

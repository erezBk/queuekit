"""Observe JSON application events from actual roles, without formatter mocks."""

import asyncio
import json
from datetime import datetime

from test_http import EMAIL, request, running_api
from test_recovery_process import processes, wait_status


def test_worker_events_include_queryable_context_without_payload(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, arrived, publish, logs):
            with running_api(env) as api:
                body = dict(EMAIL, payload=dict(EMAIL["payload"], body="private-content-8675309"))
                job = request(api, "/jobs", body, "private-key-8675309")[1]
                worker = await spawn("worker")
                await publish(job)
                _, writer = await arrived(job["id"])
                writer.write(b"release\n")
                await writer.drain()
                await wait_status(api, job["id"], "completed")
                worker.terminate()
                await asyncio.wait_for(worker.wait(), 8)
                logs.seek(0)
                output = logs.read()
                assert "private-content-8675309" not in output
                assert "private-key-8675309" not in output
                events = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
                claim = next(e for e in events if e["event"] == "claimed")
                outcome = next(e for e in events if e["event"] == "outcome_recorded")
                for entry in (claim, outcome):
                    assert entry["job_id"] == job["id"]
                    assert entry["worker_id"] and entry["attempt_token"]
                    assert entry["role"] == "worker"
                    assert entry["severity"] == "info"
                    assert entry["timestamp"].endswith("Z")
                assert claim["attempt_token"] == outcome["attempt_token"]

    asyncio.run(scenario())


def test_production_module_entrypoint_emits_claim_and_outcome_context(isolated_database):
    async def scenario():
        async with processes() as (_, env, spawn, _, publish, logs):
            with running_api(env) as api:
                job = request(api, "/jobs", EMAIL)[1]
                await publish(job)
                worker = await spawn("production_worker")
                await wait_status(api, job["id"], "completed")
                worker.terminate()
                await asyncio.wait_for(worker.wait(), 8)
                logs.seek(0)
                events = [
                    json.loads(line) for line in logs.read().splitlines() if line.startswith("{")
                ]
                for event in ("claimed", "outcome_recorded"):
                    observed = next(e for e in events if e["event"] == event)
                    assert observed["role"] == "worker"
                    assert observed["job_id"] == job["id"]
                    assert observed["worker_id"] and observed["attempt_token"]
                    assert observed["level"] == "info"
                    assert observed["message"] == event
                    assert observed["metadata"] == {
                        "role": "worker",
                        "module": "queuekit.worker",
                        "worker_id": observed["worker_id"],
                        "attempt_token": observed["attempt_token"],
                        **({"failed": False} if event == "outcome_recorded" else {}),
                    }
                    assert (
                        datetime.fromisoformat(observed["timestamp"]).utcoffset().total_seconds()
                        == 0
                    )

    asyncio.run(scenario())

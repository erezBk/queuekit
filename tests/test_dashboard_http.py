"""Dashboard extensions through real HTTP with authoritative persistence."""

import json
import os
from urllib.request import urlopen
from uuid import uuid4

from test_http import request, running_api


def test_workload_creates_normal_jobs_and_replays_as_one_durable_request(isolated_database):
    body = {
        "request_id": str(uuid4()),
        "counts": {"email": 2, "webhook": 1, "report": 1, "batch": 1},
        "priority": 2,
    }
    with running_api() as api:
        status, result, _ = request(api, "/workloads", body)
        assert status == 201
        assert result["total"] == 5 and result["replayed"] is False
        assert len(set(result["job_ids"])) == 5
        jobs = [request(api, f"/jobs/{job_id}")[1] for job_id in result["job_ids"]]
        assert [job["type"] for job in jobs] == ["email", "email", "webhook", "report", "batch"]
        assert all(job["priority"] == 2 and job["status"] == "pending" for job in jobs)
        assert jobs[-1]["payload"] == {"items": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
        status, replay, _ = request(api, "/workloads", body)
        assert status == 200 and replay["replayed"] is True
        assert replay["job_ids"] == result["job_ids"]
        changed = dict(body, counts={"email": 3})
        assert request(api, "/workloads", changed)[0] == 409
        for counts in ({"email": 101}, {"email": -1}, {"email": True}, {}, {"other": 1}):
            invalid = dict(body, request_id=str(uuid4()), counts=counts)
            assert request(api, "/workloads", invalid)[0] == 422
        page = request(api, "/jobs")[1]
        assert len(page["items"]) == 5


def test_health_stream_delivers_repeated_health_snapshots_and_disconnects(isolated_database):
    with running_api(dict(os.environ, QUEUEKIT_QUEUE=f"dashboard.absent.{uuid4().hex}")) as api:
        with urlopen(api + "/health/stream", timeout=10) as stream:
            assert stream.headers.get_content_type() == "text/event-stream"
            snapshots = []
            while len(snapshots) < 2:
                line = stream.readline().decode()
                assert line, "Stream ended before two health observations"
                if line.startswith("data: "):
                    snapshots.append(json.loads(line[6:]))
            for health in snapshots:
                assert health["status"] == "degraded"
                assert health["jobs"]["counts"]["pending"] == 0
                assert health["workers"]["fresh"] == {"idle": 0, "busy": 0, "draining": 0}
                assert health["queue"] == {"ready_messages": None, "reason": "queue_missing"}
            assert snapshots[1]["checked_at"] > snapshots[0]["checked_at"]
        assert request(api, "/health/live")[:2] == (200, {"status": "alive"})

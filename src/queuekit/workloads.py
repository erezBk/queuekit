"""Bounded, reproducible demo workloads; all generated jobs use normal submission."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, model_validator

from queuekit.models import StrictModel, Submission

MAX_WORKLOAD_JOBS = 100


class WorkloadCounts(StrictModel):
    email: Annotated[int, Field(ge=0, le=MAX_WORKLOAD_JOBS)] = 0
    webhook: Annotated[int, Field(ge=0, le=MAX_WORKLOAD_JOBS)] = 0
    report: Annotated[int, Field(ge=0, le=MAX_WORKLOAD_JOBS)] = 0
    batch: Annotated[int, Field(ge=0, le=MAX_WORKLOAD_JOBS)] = 0

    @model_validator(mode="after")
    def bounded_total(self):
        if not 1 <= sum(self.model_dump().values()) <= MAX_WORKLOAD_JOBS:
            raise ValueError(f"Choose between 1 and {MAX_WORKLOAD_JOBS} jobs in total.")
        return self


class WorkloadRequest(StrictModel):
    request_id: Annotated[UUID, Field(strict=False)]
    counts: WorkloadCounts
    priority: Annotated[int, Field(ge=1, le=3)] = 1

    def submissions(self):
        payloads = {
            "email": {"to": "reviewer@example.com", "subject": "QueueKit demo", "body": "Hello!"},
            "webhook": {"url": "https://example.com/hook", "data": {"event": "demo"}},
            "report": {"report_type": "sales", "parameters": {"source": "demo"}},
            "batch": {"items": [{"id": "a"}, {"id": "b"}, {"id": "c"}]},
        }
        return [
            Submission(type=kind, payload=payloads[kind], priority=self.priority)
            for kind, count in self.counts.model_dump().items()
            for _ in range(count)
        ]

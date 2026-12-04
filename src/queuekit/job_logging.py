"""Diagnostic job log records for JSON process output, without persistence."""

from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict


class JobLog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: UUID
    level: Literal["info", "warning", "error"]
    message: str
    metadata: dict[str, Any]
    timestamp: AwareDatetime

"""Public HTTP data contracts and validated original submission inputs."""

import math
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    JsonValue,
    field_validator,
    model_validator,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EmailPayload(StrictModel):
    to: EmailStr
    subject: Annotated[str, Field(min_length=1)]
    body: str


class WebhookPayload(StrictModel):
    url: HttpUrl
    data: dict[str, JsonValue]


class ReportPayload(StrictModel):
    report_type: Annotated[str, Field(min_length=1)]
    parameters: dict[str, JsonValue]


class BatchPayload(StrictModel):
    items: Annotated[list[JsonValue], Field(min_length=1, max_length=10)]


PAYLOADS = {
    "email": EmailPayload,
    "webhook": WebhookPayload,
    "report": ReportPayload,
    "batch": BatchPayload,
}


class Submission(StrictModel):
    type: Literal["email", "webhook", "report", "batch"]
    payload: dict[str, JsonValue]
    priority: Annotated[int, Field(ge=1, le=3)] = 1
    scheduled_at: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def representable_json(cls, value):
        def visit(item):
            if isinstance(item, str):
                if "\x00" in item:
                    raise ValueError("JSON strings cannot contain NUL characters.")
                try:
                    item.encode("utf-8")
                except UnicodeError as exc:
                    raise ValueError("Expected valid Unicode strings") from exc
            elif isinstance(item, float) and not math.isfinite(item):
                raise ValueError("JSON numbers must be finite")
            elif isinstance(item, dict):
                for key, child in item.items():
                    visit(key)
                    visit(child)
            elif isinstance(item, list):
                for child in item:
                    visit(child)

        visit(value)
        return value

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value, info):
        kind = info.data.get("type")
        if kind in PAYLOADS:
            return PAYLOADS[kind].model_validate(value).model_dump(mode="json")
        return value

    @field_validator("scheduled_at", mode="before")
    @classmethod
    def parse_schedule(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            if re.search(r"[.,]\d{7,}", value):
                raise ValueError("Timestamp must have at most six fractional digits")
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("Expected an aware RFC3339 timestamp") from exc
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Expected an aware RFC3339 timestamp")
        return value.astimezone(UTC)


class RetryRequest(StrictModel):
    expected_retry_cycle: Annotated[int, Field(ge=1)]


class ListQuery(StrictModel):
    status: (
        Literal["scheduled", "pending", "processing", "completed", "failed", "cancelled"] | None
    ) = None
    type: Literal["email", "webhook", "report", "batch"] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 20
    offset: Annotated[int, Field(ge=0)] = 0

    @field_validator("limit", "offset", mode="before")
    @classmethod
    def decimal_query_integer(cls, value):
        if isinstance(value, str):
            if not re.fullmatch(r"[+-]?[0-9]+", value):
                raise ValueError("Expected a decimal integer")
            return int(value)
        return value


class Job(BaseModel):
    id: UUID
    type: str
    payload: dict[str, JsonValue]
    status: str
    priority: int
    attempts: int
    max_attempts: int
    retry_cycle: int
    progress: dict[str, JsonValue] | None = None
    result: dict[str, JsonValue] | None
    error: dict[str, JsonValue] | None
    available_at: datetime
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_row(cls, row):
        values = {name: row[name] for name in cls.model_fields if name != "progress"}
        if row["type"] == "batch":
            count = row["completed_item_count"]
            total = len(row["payload"]["items"])
            values["progress"] = {
                "completed_items": count,
                "total_items": total,
                "percent": round(100 * count / total, 2),
            }
        return cls(**values)


class JobPage(BaseModel):
    items: list[Job]
    limit: int
    offset: int
    next_offset: int | None


class Rejection(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.details = details or {}

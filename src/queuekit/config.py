"""Shared, validated process configuration. PostgreSQL credentials use libpq PG* variables."""

import math
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True)
class Settings:
    presence_interval: float = 10
    presence_stale_seconds: float = 30
    db_timeout: float = 5
    broker_timeout: float = 5
    retry_interval: float = 1
    lease_seconds: float = 30
    heartbeat_seconds: float = 10
    lease_margin: float = 1
    outage_wait: float = 10
    job_timeout_seconds: float = 60
    drain_seconds: float = 15
    email_delay_min: float = 1
    email_delay_max: float = 3
    recovery_interval: float = 5
    scheduler_interval: float = 1
    retry_base_seconds: float = 30
    max_attempts: int = 3
    queue: str = "queuekit.jobs"
    broker_host: str = "rabbitmq"

    def __post_init__(self):
        values = (
            self.presence_interval,
            self.presence_stale_seconds,
            self.db_timeout,
            self.broker_timeout,
            self.retry_interval,
            self.lease_seconds,
            self.heartbeat_seconds,
            self.lease_margin,
            self.outage_wait,
            self.drain_seconds,
            self.job_timeout_seconds,
            self.scheduler_interval,
            self.recovery_interval,
            self.retry_base_seconds,
        )
        if any(not math.isfinite(value) or value <= 0 for value in values) or self.max_attempts < 1:
            raise ValueError("Timeouts, intervals and attempt budget must be positive")
        if self.presence_interval >= self.presence_stale_seconds:
            raise ValueError("Presence interval must be shorter than staleness")
        self.retry_deadline(datetime.now(UTC), max(1, self.max_attempts - 1))
        if not 1 <= self.email_delay_min <= self.email_delay_max <= 3:
            raise ValueError("Mock email delay must stay within 1–3 seconds")
        if self.heartbeat_seconds + self.db_timeout >= self.lease_seconds - self.lease_margin:
            raise ValueError("Heartbeat plus DB timeout must leave the lease safety margin")

    def retry_deadline(self, now, attempt):
        try:
            delay = math.ldexp(self.retry_base_seconds, attempt - 1)
            if not math.isfinite(delay):
                raise OverflowError
            return now + timedelta(seconds=delay)
        except (OverflowError, ValueError) as exc:
            raise ValueError("Retry deadline cannot be represented") from exc

    @classmethod
    def from_env(cls):
        defaults = cls()
        numeric = {
            name: float(os.getenv(f"QUEUEKIT_{name.upper()}", getattr(defaults, name)))
            for name in (
                "presence_interval",
                "presence_stale_seconds",
                "db_timeout",
                "broker_timeout",
                "retry_interval",
                "lease_seconds",
                "heartbeat_seconds",
                "lease_margin",
                "outage_wait",
                "drain_seconds",
                "job_timeout_seconds",
                "scheduler_interval",
                "recovery_interval",
                "retry_base_seconds",
                "email_delay_min",
                "email_delay_max",
            )
        }
        return cls(
            **numeric,
            max_attempts=int(os.getenv("QUEUEKIT_MAX_ATTEMPTS", "3")),
            queue=os.getenv("QUEUEKIT_QUEUE", defaults.queue),
            broker_host=os.getenv("RABBITMQ_HOST", defaults.broker_host),
        )

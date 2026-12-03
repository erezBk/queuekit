"""Shared, validated process configuration. PostgreSQL credentials use libpq PG* variables."""

import math
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_timeout: float = 5
    broker_timeout: float = 5
    retry_interval: float = 1
    lease_seconds: float = 30
    heartbeat_seconds: float = 10
    lease_margin: float = 1
    outage_wait: float = 10
    drain_seconds: float = 15
    email_delay_min: float = 1
    email_delay_max: float = 3
    max_attempts: int = 3
    queue: str = "queuekit.jobs"
    broker_host: str = "rabbitmq"

    def __post_init__(self):
        values = (
            self.db_timeout,
            self.broker_timeout,
            self.retry_interval,
            self.lease_seconds,
            self.heartbeat_seconds,
            self.lease_margin,
            self.outage_wait,
            self.drain_seconds,
        )
        if any(not math.isfinite(value) or value <= 0 for value in values) or self.max_attempts < 1:
            raise ValueError("Timeouts, intervals and attempt budget must be positive")
        if not 1 <= self.email_delay_min <= self.email_delay_max <= 3:
            raise ValueError("Mock email delay must stay within 1–3 seconds")
        if self.heartbeat_seconds >= self.lease_seconds - self.lease_margin:
            raise ValueError("Heartbeat must be shorter than lease minus safety margin")

    @classmethod
    def from_env(cls):
        defaults = cls()
        numeric = {
            name: float(os.getenv(f"QUEUEKIT_{name.upper()}", getattr(defaults, name)))
            for name in (
                "db_timeout",
                "broker_timeout",
                "retry_interval",
                "lease_seconds",
                "heartbeat_seconds",
                "lease_margin",
                "outage_wait",
                "drain_seconds",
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

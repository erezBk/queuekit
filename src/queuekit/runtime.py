"""Shared signal, bounded drain, backoff and contextual logging support."""

import asyncio
import json
import logging
import signal
import traceback
from datetime import UTC, datetime

from queuekit.config import Settings
from queuekit.job_logging import JobLog


class JsonFormatter(logging.Formatter):
    def __init__(self, role):
        super().__init__()
        self.role = role

    def format(self, record):
        data = {
            "timestamp": datetime.fromtimestamp(record.created, UTC)
            .isoformat()
            .replace("+00:00", "Z"),
            "severity": record.levelname.lower(),
            "role": self.role,
            "event": record.msg,
            "module": record.name,
        }
        for key in (
            "job_id",
            "worker_id",
            "attempt_token",
            "intent_id",
            "failed",
            "state",
            "count",
            "error_type",
            "delivery_tag",
            "method",
            "status_code",
        ):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        if record.exc_info:
            data["error_type"] = record.exc_info[0].__name__
            # Exception text, locals and source lines may contain credentials or payloads.
            data["trace"] = [
                {"file": frame.filename, "line": frame.lineno, "function": frame.name}
                for frame in traceback.extract_tb(record.exc_info[2])
            ]
        if data.get("job_id") is not None:
            entry = JobLog(
                job_id=data["job_id"],
                level="error"
                if record.levelno >= logging.ERROR
                else ("warning" if record.levelno >= logging.WARNING else "info"),
                message=record.getMessage(),
                metadata={
                    key: value
                    for key, value in data.items()
                    if key not in ("job_id", "timestamp", "severity", "event")
                },
                timestamp=datetime.fromtimestamp(record.created, UTC),
            )
            # Retain established event/severity/context fields for existing consumers.
            data.update(entry.model_dump(mode="json"))
        return json.dumps(data, default=str)


def configure_logging(role):
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter(role))
    logger = logging.getLogger("queuekit")
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False


async def pause(stop, seconds):
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except TimeoutError:
        pass


def run_role(role, drain=None):
    async def main():
        settings = Settings.from_env()
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        logging.getLogger(__name__).info("role_started")
        task = asyncio.create_task(role(settings, stop))
        stopped = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait((task, stopped), return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                await task
            else:
                try:
                    await asyncio.wait_for(asyncio.shield(task), drain or settings.drain_seconds)
                except TimeoutError:
                    logging.getLogger(__name__).warning("drain_bound_reached")
        finally:
            logging.getLogger(__name__).info("role_stopping")
            task.cancel()
            stopped.cancel()
            await asyncio.gather(task, stopped, return_exceptions=True)

    configure_logging("worker" if role.__name__ == "work" else "maintenance")
    try:
        asyncio.run(main())
    except Exception:
        logging.getLogger(__name__).exception("role_failed")
        raise SystemExit(1) from None

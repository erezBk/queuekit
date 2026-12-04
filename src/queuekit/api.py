"""HTTP adapter. Submission depends only on PostgreSQL; liveness has no dependencies."""

import logging
import re
from contextlib import asynccontextmanager
from uuid import UUID

import psycopg
from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from queuekit.health import Health
from queuekit.health_stream import HealthStream
from queuekit.models import Job, JobPage, ListQuery, Rejection, RetryRequest, Submission
from queuekit.persistence import Store
from queuekit.runtime import configure_logging
from queuekit.workloads import WorkloadRequest

health = Health()
health_stream = HealthStream(health)


@asynccontextmanager
async def lifespan(app):
    configure_logging("api")
    log.info("role_started")
    health_stream.start()
    try:
        yield
    finally:
        log.info("role_stopping")
        await health_stream.close()
        await health.close()


app = FastAPI(title="QueueKit", docs_url=None, redoc_url=None, lifespan=lifespan)
store = Store()
log = logging.getLogger(__name__)


def error(status, code, message, details=None):
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details or {}}},
    )


@app.exception_handler(Rejection)
async def rejection_handler(request, exc):
    return error(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_handler(request, exc):
    issues = [
        {
            "path": ".".join(
                str(part) for part in issue["loc"] if part not in ("body", "header", "path")
            ),
            "message": issue["msg"],
        }
        for issue in exc.errors()
    ]
    return error(422, "validation_error", "Invalid request.", {"issues": issues})


@app.exception_handler(psycopg.Error)
@app.exception_handler(TimeoutError)
async def unavailable_handler(request, exc):
    log.warning(
        "persistence_unavailable",
        extra={"method": request.method, "error_type": type(exc).__name__},
    )
    message = "Persistence is temporarily unavailable."
    if request.method == "POST" and request.url.path.endswith("/retry"):
        message = (
            "Retry may have committed. GET the current job; if resending, retain "
            "the same expected_retry_cycle."
        )
    elif request.method == "POST" and request.url.path.endswith("/cancel"):
        message = "Cancellation may have committed. GET the current job; resending cancel is safe."
    elif request.method == "POST" and request.url.path == "/workloads":
        message = "Workload may have committed. Resend the same input and request_id."
    elif request.method == "POST":
        message = (
            "Submission may have committed. Retry the same input with the same Idempotency-Key."
        )
    return error(503, "service_unavailable", message)


@app.exception_handler(Exception)
async def unexpected_handler(request, exc):
    log.error("unexpected_request_failure", exc_info=(type(exc), exc, exc.__traceback__))
    return error(500, "internal_error", "An unexpected error occurred.")


@app.get("/health/live")
async def live():
    return {"status": "alive"}


@app.get("/health")
async def diagnostics():
    data = await health.get()
    return JSONResponse(status_code=503 if data["status"] == "unavailable" else 200, content=data)


@app.get("/health/stream")
async def stream_health():
    return StreamingResponse(
        health_stream.events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/jobs", response_model=Job)
async def submit(body: Submission, request: Request, idempotency_key: str | None = Header(None)):
    keys = request.headers.getlist("idempotency-key")
    if len(keys) > 1 or (
        idempotency_key is not None
        and not re.fullmatch(r"[A-Za-z0-9_.-]{1,255}", idempotency_key, flags=re.ASCII)
    ):
        raise Rejection(
            422,
            "validation_error",
            "Invalid request.",
            {
                "issues": [
                    {
                        "path": "Idempotency-Key",
                        "message": "Expected 1–255 ASCII letters, digits, _, - or .",
                    }
                ]
            },
        )
    job, created = await store.submit(body, idempotency_key)
    log.info("job_submitted" if created else "job_replayed", extra={"job_id": job.id})
    return JSONResponse(
        status_code=201 if created else 200,
        content=job.model_dump(mode="json"),
        headers={"Location": f"/jobs/{job.id}"} if created else None,
    )


@app.post("/workloads")
async def submit_workload(body: WorkloadRequest):
    result = await store.submit_workload(body)
    log.info("workload_submitted", extra={"request_id": str(body.request_id)})
    return JSONResponse(status_code=200 if result["replayed"] else 201, content=result)


@app.get("/jobs", response_model=JobPage)
async def list_jobs(request: Request):
    for key in request.query_params:
        if len(request.query_params.getlist(key)) > 1:
            raise Rejection(
                422,
                "validation_error",
                "Invalid request.",
                {"issues": [{"path": key, "message": "Expected a single query value."}]},
            )
    try:
        query = ListQuery.model_validate(dict(request.query_params))
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    return await store.list_jobs(**query.model_dump())


@app.get("/jobs/{job_id}", response_model=Job)
async def retrieve(job_id: UUID):
    job = await store.get(job_id)
    if job is None:
        raise Rejection(404, "job_not_found", "Job was not found.")
    return job


@app.post("/jobs/{job_id}/retry", response_model=Job)
async def retry(job_id: UUID, body: RetryRequest):
    return await store.retry(job_id, body.expected_retry_cycle)


@app.post("/jobs/{job_id}/cancel", response_model=Job)
async def cancel(job_id: UUID, request: Request):
    if await request.body():
        raise Rejection(
            422,
            "validation_error",
            "Invalid request.",
            {"issues": [{"path": "body", "message": "Cancellation takes no request body."}]},
        )
    return await store.cancel(job_id)

"""Authoritative lifecycle operations; each write owns its entire bounded transaction.

Fresh connections use READ COMMITTED. A job row is locked before clock sampling or
attempt mutation. Reconciliation takes that same lock, including after an uncertain
COMMIT, so an old visible version is never evidence that an in-flight write rolled back.
"""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from queuekit.config import Settings
from queuekit.models import Job, JobPage, Rejection


@dataclass(frozen=True)
class Claim:
    kind: str
    job: Job | None = None
    token: UUID | None = None
    ttl: float = 0


class Store:
    def __init__(self, settings=None, conninfo=""):
        self.conninfo = conninfo
        self.settings = settings or Settings.from_env()

    @asynccontextmanager
    async def connection(self):
        async with asyncio.timeout(self.settings.db_timeout):
            async with await psycopg.AsyncConnection.connect(
                self.conninfo,
                connect_timeout=max(1, int(self.settings.db_timeout)),
                row_factory=dict_row,
                options="-c statement_timeout=3000 -c lock_timeout=3000 -c timezone=UTC",
            ) as conn:
                await conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                yield conn

    async def submit(self, submission, key=None):
        async with self.connection() as conn:
            result = await self._submit(conn, submission, key)
        return result  # connection context has confirmed COMMIT

    async def _submit(self, conn, submission, key=None):
        candidate = uuid4()
        # Existing-key resolution precedes new-work eligibility; validation precedes this call.
        if key is not None:
            existing = await self._existing(conn, submission, key)
            if existing:
                return existing, False
        now = (await (await conn.execute("SELECT clock_timestamp() AS now")).fetchone())["now"]
        scheduled = submission.scheduled_at is not None and submission.scheduled_at > now
        row = await (
            await conn.execute(
                """INSERT INTO jobs (id,type,payload,status,priority,max_attempts,
                requested_scheduled_at,available_at,created_at,idempotency_key,
                completed_item_count)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (idempotency_key) DO NOTHING RETURNING *""",
                (
                    candidate,
                    submission.type,
                    Jsonb(submission.payload),
                    "scheduled" if scheduled else "pending",
                    submission.priority,
                    self.settings.max_attempts,
                    submission.scheduled_at,
                    submission.scheduled_at if scheduled else now,
                    now,
                    key,
                    0 if submission.type == "batch" else None,
                ),
            )
        ).fetchone()
        if row is None:
            existing = await self._existing(conn, submission, key)
            if existing is None:
                raise psycopg.OperationalError("Concurrent key winner could not be resolved")
            result = existing, False
        else:
            if not scheduled:
                await self._intent(conn, candidate, now)
            result = Job.from_row(row), True
        return result

    async def submit_workload(self, workload):
        submissions = workload.submissions()  # Validate the complete mix before any writes.
        manifest = workload.model_dump(mode="json", exclude={"request_id"})
        async with self.connection() as conn:
            inserted = await (
                await conn.execute(
                    """INSERT INTO workloads (request_id,manifest,job_ids)
                    VALUES (%s,%s,'{}') ON CONFLICT (request_id) DO NOTHING
                    RETURNING request_id""",
                    (workload.request_id, Jsonb(manifest)),
                )
            ).fetchone()
            if inserted:
                jobs = [await self._submit(conn, submission) for submission in submissions]
                ids = [job.id for job, _ in jobs]
                await conn.execute(
                    "UPDATE workloads SET job_ids=%s WHERE request_id=%s",
                    (ids, workload.request_id),
                )
            else:
                receipt = await (
                    await conn.execute(
                        "SELECT *, manifest=%s AS matches FROM workloads WHERE request_id=%s",
                        (Jsonb(manifest), workload.request_id),
                    )
                ).fetchone()
                if not receipt["matches"]:
                    raise Rejection(
                        409, "workload_conflict", "This request ID belongs to a different workload."
                    )
                ids = receipt["job_ids"]
        return {
            "request_id": str(workload.request_id),
            "total": len(ids),
            "job_ids": [str(job_id) for job_id in ids],
            "replayed": not bool(inserted),
        }

    async def _intent(self, conn, job_id, now):
        await conn.execute(
            "INSERT INTO outbox (id,job_id,created_at) VALUES (%s,%s,%s)",
            (uuid4(), job_id, now),
        )

    async def promote_due(self, limit=20):
        async with self.connection() as conn:
            rows = await (
                await conn.execute(
                    """SELECT id FROM jobs WHERE status='scheduled'
                AND available_at<=statement_timestamp() ORDER BY available_at,id
                LIMIT %s FOR UPDATE SKIP LOCKED""",
                    (limit,),
                )
            ).fetchall()
            promoted = 0
            for candidate in rows:
                row, now = await self._locked(conn, candidate["id"])
                if row["status"] == "scheduled" and row["available_at"] <= now:
                    await conn.execute("UPDATE jobs SET status='pending' WHERE id=%s", (row["id"],))
                    await self._intent(conn, row["id"], now)
                    promoted += 1
        return promoted

    async def expired_claims(self, limit=20):
        """A bounded hint only: every candidate must be locked and rechecked."""
        async with self.connection() as conn:
            return await (
                await conn.execute(
                    """SELECT id,ownership_token FROM jobs WHERE status='processing'
                AND lease_expires_at<=statement_timestamp()
                ORDER BY lease_expires_at,id LIMIT %s""",
                    (limit,),
                )
            ).fetchall()

    async def recover(self, job_id, token):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            if self._claim_state(row, now, token).kind != "expired":
                return False
            error = {"code": "lease_expired", "message": "Worker lease expired."}
            await self._record_failure(conn, row, now, token, error, "lease_expired")
        return True

    async def _existing(self, conn, submission, key):
        row = await (
            await conn.execute(
                """SELECT *, (type=%s AND payload=%s AND priority=%s
                AND requested_scheduled_at IS NOT DISTINCT FROM %s::timestamptz) AS matches
            FROM jobs WHERE idempotency_key=%s""",
                (
                    submission.type,
                    Jsonb(submission.payload),
                    submission.priority,
                    submission.scheduled_at,
                    key,
                ),
            )
        ).fetchone()
        if row is None:
            return None
        if not row["matches"]:
            raise Rejection(409, "idempotency_conflict", "Key is already bound to different input.")
        return Job.from_row(row)

    async def get(self, job_id):
        async with self.connection() as conn:
            row = await (await conn.execute("SELECT * FROM jobs WHERE id=%s", (job_id,))).fetchone()
            return Job.from_row(row) if row else None

    async def list_jobs(self, limit=20, offset=0, status=None, type=None):
        filters, params = [], []
        for name, value in (("status", status), ("type", type)):
            if value is not None:
                filters.append(f"{name}=%s")
                params.append(value)
        where = " WHERE " + " AND ".join(filters) if filters else ""
        async with self.connection() as conn:
            rows = await (
                await conn.execute(
                    "SELECT * FROM jobs"
                    + where
                    + " ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s",
                    # PostgreSQL OFFSET is int8; larger nonnegative offsets are also empty.
                    (*params, limit + 1, min(offset, 2**63 - 1)),
                )
            ).fetchall()
            return JobPage(
                items=[Job.from_row(row) for row in rows[:limit]],
                limit=limit,
                offset=offset,
                next_offset=offset + limit if len(rows) > limit else None,
            )

    async def inspect(self, job_id):
        """Diagnostic persistence contract, not an HTTP representation or ownership proof."""
        async with self.connection() as conn:
            await conn.execute("SELECT id FROM jobs WHERE id=%s FOR UPDATE", (job_id,))
            attempts = await (
                await conn.execute(
                    "SELECT * FROM job_attempts WHERE job_id=%s "
                    "ORDER BY retry_cycle,attempt_number",
                    (job_id,),
                )
            ).fetchall()
            intents = await (
                await conn.execute(
                    "SELECT * FROM outbox WHERE job_id=%s ORDER BY created_at,id",
                    (job_id,),
                )
            ).fetchall()
            return {"attempts": attempts, "intents": intents}

    async def register_worker(self, worker_id):
        async with self.connection() as conn:
            await conn.execute(
                """INSERT INTO workers (id,started_at,last_seen_at,mode)
                VALUES (%s,clock_timestamp(),clock_timestamp(),'idle')
                ON CONFLICT (id) DO NOTHING""",
                (worker_id,),
            )

    async def report_presence(self, worker_id, mode, current_job_id=None):
        # A repeatable single statement needs no ownership reconciliation. Close
        # this private socket BEFORE cancelling its query, bypassing Psycopg's
        # otherwise lengthy server-cancel handshake during bounded worker drain.
        conn = operation = None
        try:
            async with asyncio.timeout(self.settings.db_timeout):
                conn = await psycopg.AsyncConnection.connect(
                    self.conninfo,
                    autocommit=True,
                    connect_timeout=max(1, int(self.settings.db_timeout)),
                    options="-c statement_timeout=3000 -c lock_timeout=3000 -c timezone=UTC",
                )

                async def report():
                    # Confirm DB time before issuing the write. A timed-out write
                    # may still finish on the server; its older timestamp cannot
                    # overwrite a later report, even after this socket is closed.
                    observed = (await (await conn.execute("SELECT clock_timestamp()")).fetchone())[
                        0
                    ]
                    await conn.execute(
                        """INSERT INTO workers (id,started_at,last_seen_at,mode,current_job_id)
                        VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (id) DO UPDATE SET last_seen_at=EXCLUDED.last_seen_at,
                        mode=EXCLUDED.mode,current_job_id=EXCLUDED.current_job_id
                        WHERE workers.last_seen_at < EXCLUDED.last_seen_at""",
                        (worker_id, observed, observed, mode, current_job_id),
                    )

                operation = asyncio.create_task(report())
                await asyncio.wait((operation,))
                operation.result()
        finally:
            if conn is not None:
                await conn.close()
            if operation is not None:
                operation.cancel()
                await asyncio.gather(operation, return_exceptions=True)

    @asynccontextmanager
    async def diagnostic_connection(self):
        # Separate read-only connections never borrow lifecycle transaction capacity.
        async with await psycopg.AsyncConnection.connect(
            self.conninfo,
            autocommit=True,
            connect_timeout=2,
            row_factory=dict_row,
            options="-c default_transaction_read_only=on -c statement_timeout=1000 "
            "-c lock_timeout=1000 -c timezone=UTC",
        ) as conn:
            yield conn

    async def database_probe(self):
        async with self.diagnostic_connection() as conn:
            await conn.execute("SELECT 1")

    async def job_counts(self):
        async with self.diagnostic_connection() as conn:
            rows = await (
                await conn.execute("SELECT status,count(*) AS count FROM jobs GROUP BY status")
            ).fetchall()
            counts = {r["status"]: r["count"] for r in rows}
            return {
                status: counts.get(status, 0)
                for status in (
                    "scheduled",
                    "pending",
                    "processing",
                    "completed",
                    "failed",
                    "cancelled",
                )
            }

    async def outbox_count(self):
        async with self.diagnostic_connection() as conn:
            return (
                await (
                    await conn.execute(
                        "SELECT count(*) AS count FROM outbox WHERE published_at IS NULL"
                    )
                ).fetchone()
            )["count"]

    async def worker_counts(self):
        async with self.diagnostic_connection() as conn:
            rows = await (
                await conn.execute(
                    """SELECT mode,count(*) AS count FROM workers
                WHERE last_seen_at > clock_timestamp() - %s::interval GROUP BY mode""",
                    (timedelta(seconds=self.settings.presence_stale_seconds),),
                )
            ).fetchall()
            return {
                mode: next((r["count"] for r in rows if r["mode"] == mode), 0)
                for mode in ("idle", "busy", "draining")
            }

    async def _locked(self, conn, job_id):
        row = await (
            await conn.execute(
                "SELECT * FROM jobs WHERE id=%s FOR UPDATE",
                (job_id,),
            )
        ).fetchone()
        now = (await (await conn.execute("SELECT clock_timestamp() AS now")).fetchone())["now"]
        return row, now

    def _claim_state(self, row, now, token):
        if row is None:
            return Claim("missing")
        job = Job.from_row(row)
        if row["status"] == "processing" and row["ownership_token"] == token:
            ttl = (row["lease_expires_at"] - now).total_seconds()
            return Claim("owned" if ttl > 0 else "expired", job, token, max(0, ttl))
        return Claim(row["status"], job)

    async def claim(self, job_id, worker_id, token):
        """Token is generated by the caller BEFORE this operation and retained on uncertainty."""
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            if row is None or row["status"] != "pending" or row["attempts"] >= row["max_attempts"]:
                result = self._claim_state(row, now, token)
            else:
                row = await (
                    await conn.execute(
                        """UPDATE jobs SET status='processing',
                    ownership_token=%s, lease_expires_at=%s,
                    attempts=attempts+1, started_at=COALESCE(started_at,%s), error=NULL
                    WHERE id=%s RETURNING *""",
                        (token, now + timedelta(seconds=self.settings.lease_seconds), now, job_id),
                    )
                ).fetchone()
                await conn.execute(
                    """INSERT INTO job_attempts
                    (ownership_token,job_id,retry_cycle,attempt_number,worker_id,claimed_at)
                    VALUES (%s,%s,%s,%s,%s,%s)""",
                    (token, job_id, row["retry_cycle"], row["attempts"], worker_id, now),
                )
                result = self._claim_state(row, now, token)
        return result

    async def reconcile_claim(self, job_id, token):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            result = self._claim_state(row, now, token)
        return result

    async def renew(self, job_id, token):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            state = self._claim_state(row, now, token)
            if state.kind != "owned":
                return None
            await conn.execute(
                "UPDATE jobs SET lease_expires_at=%s WHERE id=%s",
                (now + timedelta(seconds=self.settings.lease_seconds), job_id),
            )
        return self.settings.lease_seconds

    async def complete(self, job_id, token, result):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            if self._claim_state(row, now, token).kind != "owned":
                return False
            if row["type"] == "batch":
                total = len(row["payload"]["items"])
                if row["completed_item_count"] != total:
                    return False
                result = {"total_items": total, "processed_items": total}
            await conn.execute(
                """UPDATE jobs SET status='completed',result=%s,error=NULL,finished_at=%s,
                ownership_token=NULL,lease_expires_at=NULL WHERE id=%s""",
                (Jsonb(result), now, job_id),
            )
            cursor = await conn.execute(
                """UPDATE job_attempts SET outcome='completed',outcome_recorded_at=%s
                WHERE ownership_token=%s AND job_id=%s AND outcome IS NULL""",
                (now, token, job_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Owned job has no unresolved matching attempt")
        return True

    def _checkpoint_state(self, row, now, token, expected):
        if self._claim_state(row, now, token).kind != "owned":
            return "lost"
        if row["type"] != "batch":
            raise ValueError("Only batch jobs have checkpoints")
        if type(expected) is not int or not 0 <= expected < len(row["payload"]["items"]):
            raise ValueError("Expected prefix must identify an item in the batch")
        count = row["completed_item_count"]
        if count == expected + 1:
            return "confirmed"
        if count == expected:
            return "retryable"
        raise RuntimeError("Batch checkpoint differs from the retained expected prefix")

    async def checkpoint(self, job_id, token, expected):
        """Commit exactly one item, or confirm its same-owner duplicate request."""
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            state = self._checkpoint_state(row, now, token, expected)
            if state == "retryable":
                await conn.execute(
                    "UPDATE jobs SET completed_item_count=%s WHERE id=%s",
                    (expected + 1, job_id),
                )
                state = "confirmed"
        return state

    async def reconcile_checkpoint(self, job_id, token, expected):
        """Serialize with an uncertain write before permitting any item progression."""
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            state = self._checkpoint_state(row, now, token, expected)
        return state

    async def reconcile_completion(self, job_id, token):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            attempt = await (
                await conn.execute(
                    "SELECT outcome FROM job_attempts WHERE ownership_token=%s AND job_id=%s",
                    (token, job_id),
                )
            ).fetchone()
            if (
                row
                and row["status"] == "completed"
                and attempt
                and attempt["outcome"] == "completed"
            ):
                return "completed"
            return "owned" if self._claim_state(row, now, token).kind == "owned" else "lost"

    async def fail(self, job_id, token, error):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            if self._claim_state(row, now, token).kind != "owned":
                return False
            await self._record_failure(conn, row, now, token, error, "failed")
        return True

    async def _record_failure(self, conn, row, now, token, error, outcome):
        job_id = row["id"]
        exhausted = row["attempts"] == row["max_attempts"]
        available = (
            row["available_at"] if exhausted else self.settings.retry_deadline(now, row["attempts"])
        )
        cursor = await conn.execute(
            """UPDATE job_attempts SET outcome=%s,error=%s,outcome_recorded_at=%s
            WHERE ownership_token=%s AND job_id=%s AND retry_cycle=%s
            AND attempt_number=%s AND outcome IS NULL""",
            (outcome, Jsonb(error), now, token, job_id, row["retry_cycle"], row["attempts"]),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("Owned job has no unresolved matching attempt")
        await conn.execute(
            """UPDATE jobs SET status=%s,error=%s,result=NULL,finished_at=%s,
            available_at=%s,ownership_token=NULL,lease_expires_at=NULL WHERE id=%s""",
            (
                "failed" if exhausted else "scheduled",
                Jsonb(error),
                now if exhausted else None,
                available,
                job_id,
            ),
        )

    async def reconcile_failure(self, job_id, token):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            attempt = await (
                await conn.execute(
                    "SELECT * FROM job_attempts WHERE ownership_token=%s AND job_id=%s",
                    (token, job_id),
                )
            ).fetchone()
            # History proves this outcome even after promotion, another claim or manual retry.
            if attempt and attempt["outcome"] == "failed":
                return "failed"
            if self._claim_state(row, now, token).kind != "owned":
                return "lost"
            if (
                not attempt
                or attempt["outcome"] is not None
                or attempt["retry_cycle"] != row["retry_cycle"]
                or attempt["attempt_number"] != row["attempts"]
            ):
                raise RuntimeError("Owned job has no unresolved matching attempt")
            return "owned"

    async def cancel(self, job_id):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            if row is None:
                raise Rejection(404, "job_not_found", "Job was not found.")
            if row["status"] not in ("pending", "scheduled", "cancelled"):
                raise Rejection(409, "job_not_cancellable", "Job cannot be cancelled.")
            if row["status"] != "cancelled":
                row = await (
                    await conn.execute(
                        """UPDATE jobs SET status='cancelled',finished_at=%s,
                        ownership_token=NULL,lease_expires_at=NULL WHERE id=%s RETURNING *""",
                        (now, job_id),
                    )
                ).fetchone()
            result = Job.from_row(row)
        return result  # Never return success before COMMIT acknowledgement.

    async def retry(self, job_id, expected_retry_cycle):
        async with self.connection() as conn:
            row, now = await self._locked(conn, job_id)
            if row is None:
                raise Rejection(404, "job_not_found", "Job was not found.")
            if row["status"] != "failed" or row["retry_cycle"] != expected_retry_cycle:
                raise Rejection(
                    409,
                    "retry_conflict",
                    "Job cannot be retried for this cycle.",
                    {
                        "current_status": row["status"],
                        "current_retry_cycle": row["retry_cycle"],
                    },
                )
            updated = await (
                await conn.execute(
                    """UPDATE jobs SET status='pending',retry_cycle=retry_cycle+1,attempts=0,
                available_at=%s,result=NULL,error=NULL,started_at=NULL,finished_at=NULL,
                ownership_token=NULL,lease_expires_at=NULL,
                completed_item_count=CASE WHEN type='batch' THEN 0 ELSE NULL END
                WHERE id=%s RETURNING *""",
                    (now, job_id),
                )
            ).fetchone()
            await self._intent(conn, job_id, now)
            result = Job.from_row(updated)
        return result

    async def pending_intents(self, limit=20):
        async with self.connection() as conn:
            return await (
                await conn.execute(
                    """SELECT o.id,o.job_id,j.priority FROM outbox o JOIN jobs j ON j.id=o.job_id
                WHERE o.published_at IS NULL
                ORDER BY j.priority DESC,o.created_at ASC,o.id ASC LIMIT %s""",
                    (limit,),
                )
            ).fetchall()

    async def mark_published(self, intent_id):
        async with self.connection() as conn:
            await conn.execute(
                "UPDATE outbox SET published_at=clock_timestamp() "
                "WHERE id=%s AND published_at IS NULL",
                (intent_id,),
            )

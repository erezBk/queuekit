"""Representative listing plans in an owned temporary database, never development data."""

import os
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg import sql


def main():
    name = f"list_plans_{uuid4().hex}"
    with psycopg.connect(autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            env = dict(os.environ, PGDATABASE=name)
            subprocess.run([sys.executable, "-m", "queuekit.migrate"], env=env, check=True)
            with psycopg.connect(dbname=name) as conn:
                conn.execute("""
                    INSERT INTO jobs (id,type,payload,status,priority,max_attempts,
                                      available_at,created_at)
                    SELECT md5(n::text)::uuid,
                           CASE WHEN n%5=0 THEN 'webhook' ELSE 'email' END,
                           '{"fixture":"representative plan only"}'::jsonb,
                           CASE WHEN n%3=0 THEN 'scheduled' ELSE 'pending' END,
                           1+n%3,3,clock_timestamp(),
                           '2026-01-01'::timestamptz+n*interval '1 second'
                    FROM generate_series(1,2000) AS n
                """)
                conn.execute("ANALYZE jobs")
                for label, where, params in (
                    ("unfiltered", "", ()),
                    ("status", " WHERE status=%s", ("scheduled",)),
                    ("type", " WHERE type=%s", ("webhook",)),
                    ("combined", " WHERE status=%s AND type=%s", ("scheduled", "webhook")),
                ):
                    rows = conn.execute(
                        "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM jobs"
                        + where
                        + " ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s",
                        (*params, 21, 0),
                    ).fetchall()
                    print(f"PLAN {label} (2000 rows, limit+1=21, offset=0)", flush=True)
                    print("\n".join(row[0] for row in rows), flush=True)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
    print("PASS query-plan database cleanup", flush=True)


if __name__ == "__main__":
    main()

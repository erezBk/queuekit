"""Disposable infrastructure probes, deliberately separate from application code."""

import argparse
import asyncio
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import quote

import aio_pika
import psycopg
from pamqp.commands import Basic
from psycopg import sql
from yoyo import get_backend, read_migrations


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def database(token):
    """Use a dedicated database so even migration metadata is disposable."""
    name = f"queuekit_smoke_{token}"
    with psycopg.connect(
        autocommit=True, connect_timeout=5, options="-c statement_timeout=5000 -c lock_timeout=5000"
    ) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        user = quote(os.environ["PGUSER"], safe="")
        password = quote(os.environ["PGPASSWORD"], safe="")
        url = (
            f"postgresql+psycopg://{user}:{password}@{os.environ['PGHOST']}/{name}"
            "?connect_timeout=5&options=-c%20statement_timeout%3D5000%20-c%20lock_timeout%3D5000"
        )
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "001-smoke.sql").write_text(
                "CREATE TABLE migration_probe (id integer PRIMARY KEY);\n"
            )
            Path(directory, "001-smoke.rollback.sql").write_text("DROP TABLE migration_probe;\n")
            backend = get_backend(url)
            try:
                migrations = read_migrations(directory)
                with backend.lock(timeout=10):
                    backend.apply_migrations(backend.to_apply(migrations))
                    check(not backend.to_apply(migrations), "Migration not recorded")
                    with psycopg.connect(dbname=name, connect_timeout=5) as verification:
                        check(
                            verification.execute(
                                "SELECT to_regclass('migration_probe') IS NOT NULL"
                            ).fetchone()
                            == (True,),
                            "Applied migration did not create its table",
                        )
                    backend.rollback_migrations(backend.to_rollback(migrations))
            finally:
                backend.connection.close()
        with psycopg.connect(
            dbname=name, connect_timeout=5, options="-c statement_timeout=5000 -c lock_timeout=5000"
        ) as conn:
            check(conn.execute("SELECT 1").fetchone() == (1,), "SQL query failed")
            check(
                conn.execute("SELECT to_regclass('migration_probe')").fetchone() == (None,),
                "Migration rollback failed",
            )
    finally:
        with psycopg.connect(
            autocommit=True,
            connect_timeout=5,
            options="-c statement_timeout=5000 -c lock_timeout=5000",
        ) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
    print("PASS disposable migration apply/record/rollback")


def sql_probe(phase, token):
    schema = sql.Identifier(f"queuekit_smoke_{token}")
    table = sql.SQL("{}.probe").format(schema)
    with psycopg.connect(
        autocommit=True, connect_timeout=5, options="-c statement_timeout=5000 -c lock_timeout=5000"
    ) as conn:
        conn.execute("SET statement_timeout = '5s'")
        if phase == "prepare":
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
            with conn.transaction():
                conn.execute(sql.SQL("CREATE TABLE {} (value text)").format(table))
                conn.execute(sql.SQL("INSERT INTO {} VALUES ('committed')").format(table))
            try:
                with conn.transaction():
                    conn.execute(sql.SQL("INSERT INTO {} VALUES ('rolled back')").format(table))
                    raise ValueError("deliberate rollback")
            except ValueError:
                pass
        if phase in ("prepare", "verify"):
            check(
                conn.execute(sql.SQL("SELECT value FROM {}").format(table)).fetchall()
                == [("committed",)],
                "Committed/rolled-back data differs from expectation",
            )
            print(f"PASS SQL {phase}: commit/rollback or restart persistence")
        if phase == "cleanup":
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(schema))


async def broker_probe(phase, token):
    connection = await aio_pika.connect(
        host="rabbitmq",
        login=os.environ["RABBITMQ_USER"],
        password=os.environ["RABBITMQ_PASSWORD"],
        timeout=5,
    )
    async with connection:
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        queue_name = f"queuekit.smoke.{token}"
        if phase == "cleanup":
            await channel.queue_delete(queue_name, if_unused=False, if_empty=False, timeout=5)
            return
        queue = await channel.declare_queue(
            queue_name,
            durable=True,
            arguments={
                "x-queue-type": "quorum",
                "x-delivery-limit": -1,
                "x-overflow": "reject-publish",
            },
            timeout=5,
        )

        async def publish(body, priority):
            result = await channel.default_exchange.publish(
                aio_pika.Message(
                    body, priority=priority, delivery_mode=aio_pika.DeliveryMode.PERSISTENT
                ),
                routing_key=queue_name,
                mandatory=True,
                timeout=5,
            )
            check(isinstance(result, Basic.Ack), "Missing positive publisher confirmation")

        async def receive(expected):
            message = await queue.get(timeout=5)
            check(message.body == expected, f"Unexpected delivery: {message.body!r}")
            await message.ack()

        if phase == "prepare":
            check(queue.declaration_result.message_count == 0, "Smoke queue already contains data")
            # Publish the whole backlog before any receive: no prefetch or arrival race.
            for priority in (1, 3, 2):
                await publish(str(priority).encode(), priority)
            for priority in (3, 2, 1):
                await receive(str(priority).encode())
            await publish(token.encode(), 1)
            print("PASS broker routing/confirm/ack and ready backlog priority 3 > 2 > 1")
        else:
            check(queue.declaration_result.message_count == 1, "Retained message count != 1")
            await receive(token.encode())
            check(await queue.get(fail=False, timeout=5) is None, "Smoke queue not empty")
            print("PASS broker persistent message survived dependency restart")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "verify", "cleanup"))
    parser.add_argument("token", help="unique 16 lowercase hex characters; reuse across phases")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{16}", args.token):
        parser.error("token must be exactly 16 lowercase hex characters")
    async with asyncio.timeout(90):
        if args.phase == "prepare":
            await asyncio.to_thread(database, args.token)
        await asyncio.to_thread(sql_probe, args.phase, args.token)
        await broker_probe(args.phase, args.token)


if __name__ == "__main__":
    asyncio.run(main())

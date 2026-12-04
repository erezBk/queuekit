"""Real PostgreSQL wire fault and deferred-COMMIT barrier, not a persistence mock.

The proxy forwards a COMMIT to PostgreSQL, then drops only the caller's connection.
It keeps the upstream socket alive, allowing a deliberately blocked original
transaction to finish AFTER the persistence caller has received an error.
"""

import asyncio
import os
import struct
from contextlib import asynccontextmanager
from uuid import uuid4

import psycopg
from psycopg import sql


@asynccontextmanager
async def commit_fault(
    token,
    operation="INSERT",
    table="job_attempts",
    field="ownership_token",
    *,
    rollback=False,
    query_contains=None,
):
    lock_id = uuid4().int % (2**62)
    suffix = uuid4().hex
    function = sql.Identifier(f"fault_{suffix}")
    trigger = sql.Identifier(f"fault_{suffix}")
    admin = await psycopg.AsyncConnection.connect(autocommit=True)
    controller = await psycopg.AsyncConnection.connect(autocommit=True)
    await controller.execute("SELECT pg_advisory_lock(%s)", (lock_id,))
    # A deferred trigger runs inside COMMIT while the job's row lock is still held.
    await admin.execute(
        sql.SQL("""
        CREATE FUNCTION {}() RETURNS trigger LANGUAGE plpgsql AS $fn$
        BEGIN
            IF NEW.{} = {} THEN
                PERFORM pg_advisory_xact_lock({});
                {}
            END IF;
            RETURN NEW;
        END $fn$
    """).format(
            function,
            sql.Identifier(field),
            sql.Literal(str(token)),
            sql.Literal(lock_id),
            sql.SQL("RAISE EXCEPTION 'controlled commit rollback';" if rollback else ""),
        )
    )
    await admin.execute(
        sql.SQL("""
        CREATE CONSTRAINT TRIGGER {} AFTER {} ON {}
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {}()
    """).format(trigger, sql.SQL(operation), sql.Identifier(table), function)
    )
    forwarded = asyncio.Event()
    finished = asyncio.Event()
    active = set()

    async def proxy(reader, writer):
        task = asyncio.current_task()
        active.add(task)
        upstream = None
        response_task = None
        dropped = False
        selected = query_contains is None
        try:
            upstream_reader, upstream = await asyncio.open_connection(
                os.environ["PGHOST"],
                int(os.getenv("PGPORT", "5432")),
            )
            # sslmode=disable: first frame is PostgreSQL startup, without a tag byte.
            header = await reader.readexactly(4)
            length = struct.unpack("!I", header)[0]
            upstream.write(header + await reader.readexactly(length - 4))
            await upstream.drain()

            async def responses():
                while data := await upstream_reader.read(65536):
                    if not dropped:
                        writer.write(data)
                        await writer.drain()
                    elif b"COMMIT" in data or b"controlled commit rollback" in data:
                        if query_contains is not None:
                            await admin.execute(
                                sql.SQL("DROP TRIGGER IF EXISTS {} ON {}").format(
                                    trigger, sql.Identifier(table)
                                )
                            )
                        finished.set()
                        return

            response_task = asyncio.create_task(responses())
            while True:
                tag = await reader.readexactly(1)
                header = await reader.readexactly(4)
                length = struct.unpack("!I", header)[0]
                payload = await reader.readexactly(length - 4)
                if query_contains is not None and query_contains.encode() in payload:
                    selected = True
                upstream.write(tag + header + payload)
                await upstream.drain()
                if (
                    tag == b"Q"
                    and payload.rstrip(b"\x00").upper() == b"COMMIT"
                    and selected
                    and not forwarded.is_set()
                ):
                    dropped = True
                    forwarded.set()
                    writer.close()
                    await writer.wait_closed()
                    # Do not close upstream when the caller loses its connection.
                    await response_task
                    return
        except asyncio.IncompleteReadError, ConnectionError:
            pass
        finally:
            if response_task:
                response_task.cancel()
                await asyncio.gather(response_task, return_exceptions=True)
            if upstream:
                upstream.close()
                await upstream.wait_closed()
            writer.close()
            active.discard(task)

    server = await asyncio.start_server(proxy, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield (
            f"host=127.0.0.1 port={port} sslmode=disable",
            forwarded,
            controller,
            lock_id,
            finished,
        )
    finally:
        await controller.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
        server.close()
        await server.wait_closed()
        for task in list(active):
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)
        await admin.execute(
            sql.SQL("DROP TRIGGER IF EXISTS {} ON {}").format(trigger, sql.Identifier(table))
        )
        await admin.execute(sql.SQL("DROP FUNCTION {}()").format(function))
        await controller.close()
        await admin.close()


@asynccontextmanager
async def database_gate():
    """Finite process-level DB interruption; forwards real protocol bytes unchanged."""
    state = {"online": True}
    sockets = set()
    tasks = set()

    async def proxy(reader, writer):
        task = asyncio.current_task()
        tasks.add(task)
        upstream = None
        pumps = []
        sockets.add(writer)
        try:
            if not state["online"]:
                return
            remote, upstream = await asyncio.open_connection(
                os.environ["PGHOST"], int(os.getenv("PGPORT", "5432"))
            )
            sockets.add(upstream)

            async def forward(source, target):
                while data := await source.read(65536):
                    target.write(data)
                    await target.drain()

            pumps = [
                asyncio.create_task(forward(reader, upstream)),
                asyncio.create_task(forward(remote, writer)),
            ]
            await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
        except ConnectionError, OSError:
            pass
        finally:
            for pump in pumps:
                pump.cancel()
            await asyncio.gather(*pumps, return_exceptions=True)
            for connection in (writer, upstream):
                if connection:
                    connection.close()
                    sockets.discard(connection)
            tasks.discard(task)

    server = await asyncio.start_server(proxy, "127.0.0.1", 0)

    def interrupt():
        state["online"] = False
        for connection in list(sockets):
            connection.close()

    try:
        yield server.sockets[0].getsockname()[1], state, interrupt
    finally:
        interrupt()
        server.close()
        for task in list(tasks):
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.wait_for(server.wait_closed(), 3)

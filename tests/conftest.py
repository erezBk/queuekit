"""Owned database controls shared by spec 03 behavioral checks."""

import subprocess
import sys
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql


@pytest.fixture
def isolated_database(monkeypatch):
    """Own the complete listing population; never truncate shared test data."""
    name = f"controls_{uuid4().hex}"
    with psycopg.connect(autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        monkeypatch.setenv("PGDATABASE", name)
        try:
            subprocess.run([sys.executable, "-m", "queuekit.migrate"], check=True)
            yield
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))

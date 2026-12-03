"""Apply checked-in Yoyo SQL migrations; nonzero exit prevents dependent role startup."""

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

from yoyo import get_backend, read_migrations


def main():
    user = quote(os.environ["PGUSER"], safe="")
    password = quote(os.environ["PGPASSWORD"], safe="")
    query = urlencode(
        {"connect_timeout": 5, "options": "-c statement_timeout=15000 -c lock_timeout=5000"}
    )
    url = (
        f"postgresql+psycopg://{user}:{password}@{os.environ['PGHOST']}/"
        f"{os.environ['PGDATABASE']}?{query}"
    )
    backend = get_backend(url)
    try:
        migrations = read_migrations(str(Path(__file__).resolve().parents[2] / "migrations"))
        with backend.lock(timeout=15):
            backend.apply_migrations(backend.to_apply(migrations))
        print("Application migrations applied", flush=True)
    finally:
        backend.connection.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--apply"]:
        main()
    else:
        # Bound synchronous driver/network waits too, not just SQL execution time.
        subprocess.run(
            [sys.executable, "-m", "queuekit.migrate", "--apply"], check=True, timeout=60
        )

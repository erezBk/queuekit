"""Fresh, owned Compose project: real tests, startup, outage demo and automatic cleanup.

Run with the host Python (stdlib only). Never attaches to ordinary development
storage. The image contains a source snapshot; no bind mounts are used.
"""

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def cleanup(compose, project, image):
    # Compose down can miss an attached one-off when its client was interrupted.
    # The random exact project label is our ownership boundary, including test roles.
    owned = subprocess.run(
        [
            "docker",
            "container",
            "ls",
            "-aq",
            "--filter",
            f"label=com.docker.compose.project={project}",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    ).stdout.split()
    if owned:
        # Auto-removal can race this command; the final inventory is authoritative.
        subprocess.run(
            ["docker", "container", "rm", "-f", *owned],
            check=False,
            timeout=30,
            stdout=subprocess.DEVNULL,
        )
    # The random project/image were created by this invocation, never user storage.
    compose("down", "-v", "--remove-orphans", timeout=60)
    subprocess.run(
        ["docker", "image", "rm", image],
        check=False,
        timeout=30,
        stdout=subprocess.DEVNULL,
    )
    for kind in ("container", "volume", "network"):
        result = subprocess.run(
            [
                "docker",
                kind,
                "ls",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert not result.stdout.strip(), f"Owned {kind} survived cleanup: {result.stdout}"
    result = subprocess.run(
        ["docker", "image", "ls", "-q", image],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert not result.stdout.strip(), "Owned verification image survived cleanup"
    print("PASS independently confirmed owned resource cleanup", flush=True)


def main(*, spec02=False, spec03=False, spec04=False, spec05=False, spec06=False):
    spec05 = spec05 or spec06
    spec04 = spec04 or spec05
    spec03 = spec03 or spec04
    spec02 = spec02 or spec03
    token = uuid4().hex[:12]
    milestone = (
        "06"
        if spec06
        else "05"
        if spec05
        else "04"
        if spec04
        else "03"
        if spec03
        else "02"
        if spec02
        else "01"
    )
    project = f"queuekit-spec{milestone}-{token}"
    env = dict(
        os.environ,
        QUEUEKIT_IMAGE=f"queuekit-check:{token}",
        QUEUEKIT_PORT="0",
        QUEUEKIT_QUEUE=f"queuekit.check.{token}",
        QUEUEKIT_RETRY_BASE_SECONDS="1" if spec02 else "30",
        QUEUEKIT_SCHEDULER_INTERVAL="0.1" if spec02 else "1",
        QUEUEKIT_PRESENCE_INTERVAL=".2" if spec06 else "10",
        QUEUEKIT_PRESENCE_STALE_SECONDS="2" if spec06 else "30",
    )
    command = ["docker", "compose", "-p", project, "-f", str(ROOT / "docker-compose.yml")]

    def compose(*args, capture=False, timeout=180):
        result = subprocess.run(
            command + list(args),
            cwd=ROOT,
            env=env,
            check=True,
            timeout=timeout,
            text=True,
            stdout=subprocess.PIPE if capture else None,
        )
        return result.stdout.strip() if capture else None

    base = None

    def refresh_api():
        nonlocal base
        base = "http://" + compose("port", "api", "8000", capture=True)

    def http(path, body=None, key=None, raw=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Idempotency-Key"] = key
        req = Request(
            base + path,
            headers=headers,
            data=raw
            if raw is not None
            else (json.dumps(body).encode() if body is not None else None),
        )
        try:
            response = urlopen(req, timeout=8)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, json.load(response), response.headers

    def wait_complete(job_id):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            status, job, _ = http(f"/jobs/{job_id}")
            if status == 200 and job["status"] == "completed":
                assert (job["attempts"], job["retry_cycle"], job["max_attempts"]) == (1, 1, 3)
                assert job["result"]["message_id"].startswith("mock-email-")
                assert job["started_at"] and job["finished_at"]
                assert job["error"] is None and job["progress"] is None
                return job
            time.sleep(0.2)
        raise AssertionError(f"Job did not complete within 60s: {job_id}")

    try:
        compose("build", "app", timeout=300)
        if spec06:
            subprocess.run(
                ["python3", str(ROOT / "scripts/check-cleanup.py")],
                cwd=ROOT,
                env=env,
                check=True,
                timeout=90,
            )
        compose("config", "--quiet")
        compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres", "rabbitmq")
        for _ in range(2):
            compose("run", "--rm", "--no-deps", "-T", "app", "python", "-m", "queuekit.migrate")
        compose(
            "exec",
            "-T",
            "postgres",
            "sh",
            "-c",
            'createdb -U "$POSTGRES_USER" queuekit_spec01_tests',
        )
        compose(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "-e",
            "PGDATABASE=queuekit_spec01_tests",
            "app",
            "python",
            "-m",
            "queuekit.migrate",
        )
        compose(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "-e",
            "PGDATABASE=queuekit_spec01_tests",
            "-e",
            "QUEUEKIT_RETRY_BASE_SECONDS=30",
            "app",
            "python",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            timeout=600,
        )
        compose("run", "--rm", "--no-deps", "-T", "app", "ruff", "check", ".")
        compose("run", "--rm", "--no-deps", "-T", "app", "ruff", "format", "--check", ".")
        compose("up", "-d", "--wait", "--wait-timeout", "180", "api", "worker", "maintenance")
        refresh_api()
        until = time.monotonic() + 15
        while True:
            try:
                assert http("/health/live")[:2] == (200, {"status": "alive"})
                break
            except (URLError, OSError):
                if time.monotonic() >= until:
                    raise
                time.sleep(0.1)
        body = {
            "type": "email",
            "payload": {"to": "user@example.com", "subject": "Hello", "body": "Welcome"},
        }
        status, job, headers = http("/jobs", body, "spec01-demo")
        assert status == 201 and headers["Location"] == f"/jobs/{job['id']}"
        completed = wait_complete(job["id"])
        assert http("/jobs", body, "spec01-demo")[:2] == (200, completed)
        changed = dict(body, payload=dict(body["payload"], subject="Different"))
        assert http("/jobs", changed, "spec01-demo")[0] == 409
        print(
            "PASS composed startup, migration replay, completion, key replay/conflict", flush=True
        )

        compose("stop", "-t", "10", "rabbitmq")
        status, waiting, _ = http("/jobs", body, "spec01-broker-outage")
        assert status == 201 and waiting["status"] == "pending"
        assert http("/health/live")[0] == 200
        if spec06:
            assert http("/health")[0] == 503
            assert http("/health")[1]["dependencies"]["broker"]["status"] != "up"
        time.sleep(1.2)
        assert http(f"/jobs/{waiting['id']}")[1]["status"] == "pending"
        compose("up", "-d", "--wait", "--wait-timeout", "180", "rabbitmq")
        wait_complete(waiting["id"])
        print("PASS broker-independent submission and retained-intent completion", flush=True)

        if spec02:
            from spec02_demo import run

            run(compose, http)

        if spec03:
            from spec03_demo import run

            compose(
                "run", "--rm", "--no-deps", "-T", "app", "python", "scripts/list_query_plans.py"
            )
            run(compose, http)

        if spec04:
            from spec04_demo import run

            run(compose, http)

        if spec05:
            from spec05_demo import run

            run(compose, http)

        if spec06:
            from spec06_demo import run

            run(compose, http, refresh_api)

            from timeouts_demo import run as timeout_demo

            timeout_demo(compose, http)

        compose("stop", "-t", "10", "postgres", "rabbitmq")
        assert http("/health/live")[:2] == (200, {"status": "alive"})
        if spec06:
            started = time.monotonic()
            code, diagnostic, _ = http("/health")
            assert code == 503 and diagnostic["status"] == "unavailable"
            assert time.monotonic() - started < 6
            assert diagnostic["dependencies"]["database"]["status"] != "up"
        status, response, _ = http("/jobs", body, "spec01-db-outage")
        assert status == 503 and "may have committed" in response["error"]["message"]
        assert http(f"/jobs/{job['id']}")[0] == 503
        if spec03:
            assert http("/jobs")[0] == 503
            status, response, _ = http(f"/jobs/{job['id']}/cancel", raw=b"")
            assert (
                status == 503 and "Cancellation may have committed" in response["error"]["message"]
            )
        print("PASS dependency-free liveness and safe persistence failure", flush=True)
        compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres", "rabbitmq")
        compose("stop", "-t", "20", "worker", "maintenance", "api")
        with tempfile.TemporaryDirectory(prefix="queuekit-migration-gate-") as temporary:
            override = Path(temporary, "failure.yml")
            override.write_text(
                "services:\n  migrate:\n    command: [python, -c, 'raise SystemExit(7)']\n"
            )
            try:
                compose("-f", str(override), "up", "-d", "--wait", "--wait-timeout", "30", "api")
            except subprocess.CalledProcessError:
                assert compose("ps", "--status", "running", "-q", "api", capture=True) == ""
            else:
                raise AssertionError("A failed migration allowed API startup")
        print("PASS migration failure prevents application startup", flush=True)
        print(f"PASS spec {milestone} isolated verification ({project})", flush=True)
    except BaseException:
        subprocess.run(command + ["ps", "-a"], cwd=ROOT, env=env, timeout=20)
        subprocess.run(command + ["logs", "--tail=60"], cwd=ROOT, env=env, timeout=20)
        raise
    finally:
        cleanup(compose, project, env["QUEUEKIT_IMAGE"])


if __name__ == "__main__":
    main()

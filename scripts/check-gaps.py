"""Run selected behavioral checks in a fresh owned Compose project, then clean up."""

import os
import runpy
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main():
    token = uuid4().hex[:12]
    project = f"queuekit-gaps-{token}"
    image = f"queuekit-gaps:{token}"
    env = dict(os.environ, QUEUEKIT_IMAGE=image, QUEUEKIT_PORT="0")
    command = ["docker", "compose", "-p", project, "-f", str(ROOT / "docker-compose.yml")]

    def compose(*args, timeout=300):
        subprocess.run(command + list(args), cwd=ROOT, env=env, check=True, timeout=timeout)

    try:
        compose("build", "app")
        compose("up", "-d", "--wait", "postgres", "rabbitmq")
        compose("run", "--rm", "--no-deps", "-T", "app", "python", "-m", "queuekit.migrate")
        compose(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "app",
            "python",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            *sys.argv[1:],
            timeout=600,
        )
    finally:
        cleanup = runpy.run_path(str(ROOT / "scripts/check-spec01.py"))["cleanup"]
        cleanup(compose, project, image)


if __name__ == "__main__":
    main()

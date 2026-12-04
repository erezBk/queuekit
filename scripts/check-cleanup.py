"""Real owned one-off failure cleanup, using an already built image."""

import os
import runpy
import subprocess
from pathlib import Path
from uuid import uuid4


def main():
    root = Path(__file__).resolve().parents[1]
    cleanup = runpy.run_path(str(root / "scripts/check-spec01.py"))["cleanup"]
    project = "queuekit-cleanup-" + uuid4().hex[:12]
    image = "queuekit-cleanup:" + uuid4().hex[:12]
    env = dict(os.environ, QUEUEKIT_IMAGE=image)
    command = ["docker", "compose", "-p", project, "-f", str(root / "docker-compose.yml")]

    def compose(*args, capture=False, timeout=60):
        result = subprocess.run(
            command + list(args),
            env=env,
            text=True,
            check=True,
            capture_output=capture,
            timeout=timeout,
        )
        return result.stdout.strip() if capture else None

    subprocess.run(
        ["docker", "image", "tag", os.environ.get("QUEUEKIT_IMAGE", "queuekit-local"), image],
        check=True,
        timeout=20,
    )
    try:
        compose("run", "--no-deps", "-d", "app", "python", "-c", "import time; time.sleep(60)")
        raise RuntimeError("controlled verifier failure while one-off is running")
    except RuntimeError:
        print("Observed controlled verification failure with live owned one-off", flush=True)
    finally:
        cleanup(compose, project, image)
    print("PASS failure-path cleanup of live one-off, network and unique image", flush=True)


if __name__ == "__main__":
    main()

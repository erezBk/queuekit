"""Fresh spec 01–04 real-service regressions, faults, drain and composed recovery."""

import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("check-spec01.py")))["main"](spec04=True)

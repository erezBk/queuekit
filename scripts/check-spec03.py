"""Fresh spec 01–03 regressions, query plans and composed cancellation demonstrations."""

import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("check-spec01.py")))["main"](spec03=True)

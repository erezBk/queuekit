"""Fresh spec 01–05 regressions, resumable batch journeys and owned cleanup."""

import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("check-spec01.py")))["main"](spec05=True)

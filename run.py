#!/usr/bin/env python3
"""Run ops without installing it: `python <checkout>/run.py --root <workspace> <command> ...`.

The script puts its own ``src`` folder first on the import path, so it works from any current folder and
never picks up another package that happens to be called ``ops_core``. The path is also exported through
PYTHONPATH so a Python process started by ops finds the same code.
"""
import os
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parent / "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)
os.environ["PYTHONPATH"] = SRC + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else "")

from ops_core.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

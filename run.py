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


def _root_from_checkout(argv):
    """Let `--root .` (or no --root) mean the workspace even when run from inside the checkout folder.

    The checkout folder is never a workspace root itself: its parent is. So a root that resolves to the
    checkout is replaced by its parent; every other root is left untouched.
    """
    checkout = Path(__file__).resolve().parent
    out, i, seen = [], 0, False
    while i < len(argv):
        arg = argv[i]
        if arg == "--root" and i + 1 < len(argv):
            seen = True
            value = argv[i + 1]
            if Path(value).resolve() == checkout:
                value = str(checkout.parent)
            out += [arg, value]
            i += 2
            continue
        if arg.startswith("--root="):
            seen = True
            value = arg[len("--root="):]
            if Path(value).resolve() == checkout:
                arg = "--root=" + str(checkout.parent)
        out.append(arg)
        i += 1
    if not seen and Path.cwd().resolve() == checkout:
        out = ["--root", str(checkout.parent)] + out
    return out


if __name__ == "__main__":
    sys.exit(main(_root_from_checkout(sys.argv[1:])))

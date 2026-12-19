"""Walk the files of a folder."""
import os
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}


def iter_files(folder, skip=None):
    """Every file below `folder`, in a stable order, without version control, caches and the folder `skip`."""
    skip = Path(skip).resolve() if skip else None
    found = []
    for current, directories, names in os.walk(folder):
        here = Path(current)
        directories[:] = sorted(name for name in directories if name not in SKIP_DIRS and (here / name).resolve() != skip)
        found += [here / name for name in sorted(names) if (here / name).is_file()]
    return found

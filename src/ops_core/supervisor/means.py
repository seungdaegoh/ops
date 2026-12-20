"""The means: the files a result is made with (a writing skill, a converter). Each checked round keeps a copy with its hashes,
so a change can be seen and the round that scored best can be put back.

Only files the user's work may change are accepted: inside the workspace, outside Core's state folder, and never the skills an
extension brings (a copy of them is fine).
"""
import hashlib
import json
from pathlib import Path

_SKIP = {".git", "__pycache__"}


def files_of(root, names, excluded=()):
    """{path below the root: Path} of every file the names stand for; ValueError when a name may not be a means."""
    root = Path(root).resolve()
    excluded = [Path(item).resolve() for item in excluded]

    def check(path, name):
        if not path.is_relative_to(root):
            raise ValueError("means must be inside the workspace: %s" % name)
        for item in excluded:
            if path.is_relative_to(item) or item.is_relative_to(path):
                raise ValueError("means may not include %s (Core's records and extension skills stay as they are; use a copy): %s"
                                 % (item, name))

    found = {}
    for name in names:
        path = Path(name)
        path = path if path.is_absolute() else root / path
        if path.is_symlink():
            raise ValueError("means may not contain symbolic links: %s" % name)
        path = path.resolve()
        check(path, name)
        if not path.exists():
            raise ValueError("means does not exist: %s" % name)
        for item in (sorted(path.rglob("*")) if path.is_dir() else [path]):
            if _SKIP & set(item.relative_to(path).parts) or item.suffix == ".pyc":
                continue
            if item.is_symlink():
                raise ValueError("means may not contain symbolic links: %s" % item)
            if item.is_file():
                check(item.resolve(), name)
                found[item.resolve().relative_to(root).as_posix()] = item
    return found


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _digest(hashes):
    return _sha(json.dumps(hashes, sort_keys=True).encode())


def snapshot(root, work_dir, names, round_no, excluded=()):
    """Copy the means into the work folder and return {sha256, files, snapshot}. `snapshot` is relative to the work folder."""
    files = files_of(root, names, [work_dir, *excluded])
    if not files:
        raise ValueError("means contains no files")
    contents = {name: path.read_bytes() for name, path in sorted(files.items())}
    hashes = {name: _sha(data) for name, data in contents.items()}
    digest = _digest(hashes)
    label = "round-%s-%s" % (round_no, digest[:16])
    folder = Path(work_dir) / "means" / label
    for name, data in contents.items():
        dest = folder / "files" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    return {"sha256": digest, "files": hashes, "snapshot": "means/%s" % label}


def restore(root, work_dir, record, names, excluded=()):
    """Put the means back as `record` has them. The state before is copied first, so nothing is lost.
    Returns {restored, removed, backup}."""
    root, folder = Path(root).resolve(), Path(work_dir) / record["snapshot"]
    wanted = {}
    for name, digest in record["files"].items():
        source = folder / "files" / name
        if not source.is_file() or _sha(source.read_bytes()) != digest:
            raise ValueError("the kept copy of %s is missing or changed; nothing was restored" % name)
        dest = (root / name).resolve()
        if not dest.is_relative_to(root):
            raise ValueError("the kept copy leaves the workspace: %s" % name)
        wanted[name] = source
    present = [name for name in names if (root / name).exists()]
    current = files_of(root, present, [work_dir, *excluded]) if present else {}
    backup = snapshot(root, work_dir, present, "before-restore", excluded) if current else None
    removed = sorted(set(current) - set(wanted))
    for name in removed:
        (root / name).unlink()
    restored = []
    for name, source in sorted(wanted.items()):
        dest, data = root / name, source.read_bytes()
        if not dest.is_file() or dest.read_bytes() != data:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            restored.append(name)
    return {"restored": restored, "removed": removed, "backup": backup["snapshot"] if backup else None}

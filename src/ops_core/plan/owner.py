"""Who writes the plan file: Core by default, an attached stack only after the user approved its declaration.

The only part of the user's settings file that Core ever changes is the `plan` entry, and only on that approval.
"""
import json
import os
import tempfile
from pathlib import Path

from ops_core.core.config import read_json_object
from ops_core.core.lock import replace_atomic

CORE = "core"
SETTINGS_NAME = "ops.json"


class PlanConflict(ValueError):
    pass


def plan_owner(config):
    """Name of the stack that owns the plan file, or None when Core owns it."""
    owner = (config.get("plan") or {}).get("owner")
    return None if owner in (None, "", CORE) else owner


def plan_location(config):
    """The plan file as ops.json names it, or None for the default. `plan.file` is the user's own choice and wins: it may
    be outside the workspace. Without it an owner's file is `plan.source` and Core's view is `plan.view`."""
    plan = config.get("plan") or {}
    return plan.get("file") or plan.get("source" if plan_owner(config) else "view") or None


def outside_note(ctx):
    """What to tell the user when the plan file is outside the workspace, else None. An agent that was given only the
    workspace folder cannot read or write it."""
    chosen = plan_location(ctx.config)
    if not chosen:
        return None
    path = Path(os.path.abspath(Path(ctx.root) / Path(chosen).expanduser()))
    try:
        path.resolve().relative_to(Path(ctx.root).resolve())
        return None
    except ValueError:
        return ("the plan file is outside the Ops work folder. If your agent workspace does not already include it, "
                "add the folder %s (Claude Code: /add-dir, or the app's add-folder button)" % path.parent)


def same_claim(current, written):
    """The entry is still the one an approval wrote; the user's `plan.file` may have been set or changed since."""
    def rest(value):
        return {key: item for key, item in (value or {}).items() if key != "file"}
    return rest(current) == rest(written)


def restored(previous, current):
    """What to put back when an owner leaves: the earlier entry, with the plan file the user chose meanwhile."""
    value = dict(previous or {})
    if (current or {}).get("file"):
        value["file"] = current["file"]
    return value or None


def settings_path(root):
    return Path(root) / SETTINGS_NAME


def read_plan(root):
    """The `plan` entry of the user's settings file, or None."""
    path = settings_path(root)
    return read_json_object(path).get("plan") if path.is_file() else None


def write_plan(root, value):
    """Replace only the `plan` entry (None removes it); every other setting is kept."""
    path = settings_path(root)
    if not path.is_file():
        raise PlanConflict("%s not found; run setup first" % path)
    data = read_json_object(path)
    if value is None:
        data.pop("plan", None)
    else:
        data["plan"] = value
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        replace_atomic(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def server_defines_plan(config):
    """True when server-owned settings fix the plan entry: a workspace change could not take effect."""
    return any(label == "server settings" and path and "plan" in read_json_object(path) for label, path in config.sources)


def claim_value(ctx, owner, source):
    """Check that `owner` may take the plan file and return (previous entry, new entry)."""
    if server_defines_plan(ctx.config):
        raise PlanConflict("server settings define the plan entry; ask the administrator")
    previous = read_plan(ctx.root)
    current = (previous or {}).get("owner")
    if current not in (None, "", CORE, owner):
        raise PlanConflict("the plan file is already owned by %r; detach it or choose which file to use" % current)
    value = dict(previous or {})
    value.update(owner=owner, source=source)
    return previous, value

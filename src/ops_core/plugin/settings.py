"""Default settings a plugin brings (`settings` in plugin.json): shown at inspect, written into `ops.json` only on approval.

A plugin may bring a block of its own, the week start (`timezone`, `reset`), the time limit of one run (`run_limits`) and more names for the work id that `work exec`
hands to a tool (`work.exec_env_aliases`, names ending in `_WORK_ID`); no other setting of Core. A value that is already there is never replaced unless the user chose the plugin's for that key.
"""
import json
import os
import re
import tempfile
from pathlib import Path

from ops_core.core.config import DEFAULTS, read_json_object
from ops_core.core.lock import replace_atomic
from ops_core.ext.registry import CORE_SETTING_KEYS

WEEK_START = ("timezone", "reset")
GOES_WITH_PLUGIN = ("run_start.auto_after_minutes",)     # it makes runs start by themselves
_CORE = set(DEFAULTS) | set(CORE_SETTING_KEYS) | {"plan", "project"}
_ALIAS = re.compile(r"[A-Z][A-Z0-9_]*_WORK_ID")       # a narrow form: it must not replace PATH and the like


def check(value):
    """{"a path such as `block.key` or `reset`": value}"""
    if not isinstance(value, dict):
        raise ValueError("settings is a JSON object")
    flat = {}
    for key, item in value.items():
        if key in WEEK_START:
            flat[key] = item
            continue
        if key == "work":
            names = item.get("exec_env_aliases") if isinstance(item, dict) and list(item) == ["exec_env_aliases"] else None
            if not isinstance(names, list) or not all(isinstance(n, str) and _ALIAS.fullmatch(n) for n in names):
                raise ValueError("work takes only exec_env_aliases, a list of names that end in _WORK_ID")
            flat["work.exec_env_aliases"] = names
            continue
        if key == "run_limits":
            hours = item.get("execution_hours") if isinstance(item, dict) and list(item) == ["execution_hours"] else None
            if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 0 < hours < float("inf"):
                raise ValueError("run_limits takes only execution_hours, a number above 0")
            flat["run_limits.execution_hours"] = hours
            continue
        if key in _CORE or "." in key or not isinstance(item, dict):
            raise ValueError("a plugin may bring a settings block of its own, timezone, reset, run_limits and work.exec_env_aliases; not %r" % key)
        for name, inner in item.items():
            if key == "run_start" and (name != "auto_after_minutes" or isinstance(inner, bool)
                                       or not isinstance(inner, int) or inner < 1):
                raise ValueError("run_start takes auto_after_minutes, a whole number of 1 or more")
            flat["%s.%s" % (key, name)] = inner
    return flat


def _file(root):
    return Path(root) / "ops.json"


def _read(root):
    return read_json_object(_file(root)) if _file(root).is_file() else {}


def _get(data, path):
    block, _, name = path.partition(".")
    if not name:
        return block in data, data.get(block)
    inner = data.get(block)
    return (isinstance(inner, dict) and name in inner), (inner.get(name) if isinstance(inner, dict) else None)


def plan(root, flat):
    """What an approval would write, what is already so, and where the user has another value."""
    data, out = _read(root), {"add": {}, "same": [], "differs": {}}
    for path, value in flat.items():
        there, current = _get(data, path)
        if not there:
            out["add"][path] = value
        elif current == value:
            out["same"].append(path)
        else:
            out["differs"][path] = {"yours": current, "plugin": value}
    return out


def _write(root, data):
    path = _file(root)
    fd, temporary = tempfile.mkstemp(prefix=".ops-", suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    replace_atomic(temporary, str(path))


def apply(root, flat, use=()):
    """Write the missing values and those the user chose in `use`. Returns {path: value written}."""
    unknown = sorted(set(use) - set(flat))
    if unknown:
        raise ValueError("the plugin brings no setting %s" % ", ".join(unknown))
    found = plan(root, flat)
    written = dict(found["add"], **{path: flat[path] for path in use if path in found["differs"]})
    if not written:
        return {}
    if not _file(root).is_file():
        raise ValueError("ops.json not found; run setup first")
    data = _read(root)
    for path, value in written.items():
        block, _, name = path.partition(".")
        if not name:
            data[block] = value
        else:
            if not isinstance(data.get(block), dict):
                data[block] = {}
            data[block][name] = value
    _write(root, data)
    return written


def leftovers(root, written):
    """The values written for a plugin that nobody changed since. The week start stays: recorded usage depends on it."""
    data = _read(root)
    return {path: value for path, value in (written or {}).items()
            if path not in WEEK_START and _get(data, path) == (True, value)}


def remove(root, paths):
    data = _read(root)
    for path in paths:
        block, _, name = path.partition(".")
        if not name:
            data.pop(block, None)
            continue
        data[block].pop(name, None)
        if not data[block]:
            del data[block]
    if paths:
        _write(root, data)

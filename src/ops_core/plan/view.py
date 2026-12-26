"""Generate the read-only Markdown view of structured plan items."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

from ops_core.core.lock import lock_exclusive, replace_atomic, unlock
from ops_core.plan import project
from ops_core.plan.owner import plan_owner

_MARKER = "<!-- ops: generated plan view; edit through talk -->"
_LEGACY_MARKERS = ("<!-- ops: generated plan view; edit through supervise -->",)   # views written before the rename
DEFAULT_VIEW = "todo.md"


# one character for each status, shown before the heading of an item
STATUS_MARKS = {"planned": "○", "ready": "◎", "in_progress": "▶", "blocked": "✖", "completed": "✔", "cancelled": "⊘"}


def _label(item, numbers, default_code):
    """`T01 [RU]`: the project-wide number of the item and its project code (the item's own, else the workspace's)."""
    code = item.get("project") or default_code
    number = "T%02d" % numbers[item["id"]]
    return "%s [%s]" % (number, code) if code else number


def render_todo(items, default_code=None, numbers=None):
    """The read-only Markdown view. Each heading starts with a status mark, the item number and the project code, and ends with
    the item's own id; a table of contents (number, status, title) comes first. `numbers` is {id: number}; without it the
    items are numbered by their order (a stored `number` is the caller's to pass in)."""
    if numbers is None:
        numbers = {}
        for item in items:
            numbers[item["id"]] = item["number"] if isinstance(item.get("number"), int) else len(numbers) + 1
    lines = [_MARKER, "", "# Work plan", ""]
    if not items:
        lines.append("No plan items yet.")
    else:
        lines.extend(("| No. | Status | Title |", "|---|---|---|"))
        for item in items:
            lines.append("| %s | %s %s | %s |" % (_label(item, numbers, default_code), STATUS_MARKS.get(item["status"], "?"),
                                                  item["status"], item["title"].replace("|", "\\|")))
        lines.append("")
    for item in items:
        lines.extend(("## %s %s %s (%s)" % (STATUS_MARKS.get(item["status"], "?"), _label(item, numbers, default_code), item["title"], item["id"]),
                      "", "- Status: %s" % item["status"]))
        if item.get("target"):
            lines.append("- Target: %s" % item["target"])
        if item.get("depends_on"):
            lines.append("- Depends on: %s" % ", ".join(item["depends_on"]))
        if item.get("work_ids"):
            lines.append("- Work: %s" % ", ".join(item["work_ids"]))
        acceptance = item.get("acceptance") or []
        if isinstance(acceptance, str):
            acceptance = [acceptance]
        if acceptance:
            lines.append("- Acceptance:")
            lines.extend("  - %s" % value for value in acceptance)
        if item.get("leftovers"):
            lines.append("- Left over: %s" % ", ".join(item["leftovers"]))
        if item.get("open_questions"):
            lines.append("- Open questions:")
            lines.extend("  - %s" % value for value in item["open_questions"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def sync_view(ctx, items, path=None):
    """Write an owned read-only plan view; preserve unowned files and back up manual edits."""
    plan = ctx.config.get("plan") or {}
    owner = plan_owner(ctx.config)
    if owner or ("view" in plan and plan["view"] is None):
        return {"path": None, "written": False, "conflict": False, "backup": None, "owner": owner}
    configured = plan.get("view") or plan.get("file")
    path = path or (Path(configured).expanduser() if configured else ctx.root / DEFAULT_VIEW)
    if not path.is_absolute():
        path = ctx.root / path
    path = path.resolve()
    meta = ctx.state_dir / "plan" / "view.json"
    lock_path = meta.with_suffix(".lock")
    content = render_todo(items, project.settings(ctx)["code"], project.display_numbers(ctx, items))
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    meta.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lock:
        lock_exclusive(lock)
        try:
            previous = {}
            try:
                previous = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            if path.exists():
                old = path.read_text(encoding="utf-8", errors="replace")
                if _MARKER not in old and not any(m in old for m in _LEGACY_MARKERS):
                    return {"path": str(path), "written": False, "conflict": True, "backup": None}
                old_hash = hashlib.sha256(old.encode("utf-8")).hexdigest()
                if (previous.get("sha256") and previous["sha256"] != old_hash) or (not previous.get("sha256") and old_hash != digest):
                    backup = meta.parent / "todo.edited.md"
                    if backup.exists():
                        backup = meta.parent / ("todo.edited-%s.md" % ctx.now.strftime("%Y%m%dT%H%M%S.%f%z"))
                    _atomic_write(backup, old)
                    backup_path = str(backup)
                else:
                    backup_path = None
            else:
                backup_path = None
            _atomic_write(path, content)
            _atomic_write(meta, json.dumps({"path": str(path), "sha256": digest}, indent=2, sort_keys=True) + "\n")
            return {"path": str(path), "written": True, "conflict": False, "backup": backup_path, "items": len(items)}
        finally:
            unlock(lock)


def _atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        replace_atomic(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

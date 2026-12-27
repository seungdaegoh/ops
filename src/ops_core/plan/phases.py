"""The project plan, `plan.md`: projects, their status and their current phase. Optional; a person writes it.

Only these lines are read, the rest is left alone:

    ## Project CODE — name
    - Goal: ...
    - Status: active            (active | paused | completed | cancelled; active when left out)
    - Current Phase: 2          (the leading number; no line = not started)
    ### Phase 1 — name
    - Done when: ...

A project that cannot be read holds only its own items: nothing is guessed. Commands change only the `Current Phase` and `Status`
lines, and only with the words of the user's approval.
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from ops_core.core.lock import replace_atomic
from ops_core.plan import project as project_mod

STATUSES = ("active", "paused", "completed", "cancelled")
_PROJECT = re.compile(r"^##\s+Project\s+([A-Za-z0-9._]+)\s*(?:[—–-]\s*(.*?))?\s*$")
_PHASE = re.compile(r"^###\s+Phase\s+(\S+)\s*(?:[—–-]\s*(.*?))?\s*$")
_FIELD = re.compile(r"^(-\s+)(Goal|Status|Current Phase|Done when)(\s*:\s*)(.*?)(\s*)$")


def location(ctx):
    """(path, configured): `project.plan_file` of ops.json, else <workspace>/plan.md."""
    block = ctx.config.get("project") or {}
    chosen = block.get("plan_file") if isinstance(block, dict) else None
    path = Path(str(chosen)).expanduser() if chosen else Path("plan.md")
    return (path if path.is_absolute() else Path(ctx.root) / path), bool(chosen)


def parse(text):
    """{"projects": {code: {...}}, "errors": [{"line", "project", "problem"}]}"""
    projects, errors, current, phase, fenced = {}, [], None, None, False

    def wrong(line, problem):
        errors.append({"line": line, "project": current["code"], "problem": problem})

    for number, line in enumerate(text.splitlines(), 1):
        line = line.rstrip("\r\n").lstrip("\ufeff")
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if fenced:
            continue
        head = _PROJECT.match(line)
        if head:
            code = head.group(1)
            if code in projects:
                current, phase = projects[code], None
                wrong(number, "project %s appears twice" % code)
                current = None
                continue
            current, phase = {"code": code, "name": head.group(2) or "", "goal": "", "status": "active", "phase": None,
                              "phases": {}, "line": number, "status_line": None, "phase_line": None}, None
            projects[code] = current
            continue
        if current is None:
            continue
        if line.startswith("## ") or line.startswith("# "):
            current = None
            continue
        head = _PHASE.match(line)
        if head:
            if not head.group(1).isdigit() or int(head.group(1)) in current["phases"]:
                wrong(number, "phase headings need one number each")
                phase = None
                continue
            phase = current["phases"].setdefault(int(head.group(1)), {"name": head.group(2) or "", "done_when": ""})
            continue
        field = _FIELD.match(line)
        if not field:
            continue
        name, value = field.group(2), field.group(4)
        if name == "Done when":
            if phase is not None:
                phase["done_when"] = value
        elif phase is not None:
            continue
        elif name == "Goal":
            current["goal"] = value
        elif name == "Status":
            word = value.split()[0] if value.split() else ""
            current["status_line"] = number
            if word in STATUSES:
                current["status"] = word
            else:
                wrong(number, "Status is one of %s, not %r" % (", ".join(STATUSES), value))
        else:
            plain = value.lstrip("*_ ")           # the number may be written in bold
            leading = re.match(r"\d+", plain)
            current["phase_line"] = number
            if leading:
                current["phase"] = int(leading.group())
            elif not plain.casefold().startswith(("none", "not started", "없음", "-")):
                wrong(number, "Current Phase starts with a number, not %r" % value)
    for code, row in projects.items():
        if row["phase"] is not None and row["phases"] and row["phase"] not in row["phases"]:
            errors.append({"line": row["phase_line"], "project": code, "problem": "there is no Phase %d" % row["phase"]})
    return {"projects": projects, "errors": errors}


def read(ctx):
    path, configured = location(ctx)
    out = {"path": str(path), "exists": path.is_file(), "configured": configured, "projects": {}, "errors": []}
    if out["exists"]:
        data = path.read_bytes()
        out.update(parse(data.decode("utf-8")), sha256=hashlib.sha256(data).hexdigest())
    elif configured:
        out["errors"] = [{"line": None, "project": None, "problem": "the plan file %s is missing" % path}]
    return out


def why_held(plan, code, phase):
    """Why work of `phase` of project `code` may not start now, or None."""
    if not plan["exists"]:
        return plan["errors"][0]["problem"] if plan["errors"] else None
    for error in plan["errors"]:
        if error["project"] == code:
            return "%s line %s: %s" % (Path(plan["path"]).name, error["line"], error["problem"])
    row = plan["projects"].get(code)
    if row is None:
        return "project %s is not in %s" % (code or "(none)", Path(plan["path"]).name)
    if row["status"] != "active":
        return "project %s is %s" % (code, row["status"])
    if row["phase"] != phase:
        return "project %s is in %s, this is work of Phase %s" % (
            code, "Phase %d" % row["phase"] if row["phase"] is not None else "no phase yet (not started)", phase)
    return None


def phase_of(ctx, registry, task, item):
    """(project code, phase) of one task, or None when it belongs to no phase. A plugin's answer comes first."""
    for name, resolver in registry.task_phases:
        try:
            found = resolver(ctx, task)
        except Exception as exc:  # noqa: BLE001  an answer that fails is not "no phase"
            raise ValueError("plugin %s could not tell the phase of %s: %s: %s" % (name, task, type(exc).__name__, exc))
        if found:
            return found[0], int(found[1])
    if item and item.get("phase") is not None:
        return project_mod.item_code(ctx, item), item["phase"]
    return None


def held(ctx, registry, tasks, items):
    """One line for each named task that may not start now. `items`: {id: Core plan item} (empty when a plugin owns the todo)."""
    plan, lines = None, []
    for task in tasks:
        found = phase_of(ctx, registry, task, items.get(task))
        if found is None:
            continue
        plan = plan or read(ctx)
        if not plan["exists"] and not plan["configured"]:
            continue
        reason = why_held(plan, *found)
        if reason:
            lines.append("%s: %s" % (task, reason))
    return lines


def active_note(ctx):
    """For work started without naming an item: which projects have a current phase."""
    plan = read(ctx)
    rows = ["%s Phase %d" % (code, row["phase"]) for code, row in sorted(plan["projects"].items())
            if row["status"] == "active" and row["phase"] is not None]
    return "work on a project names its plan item (--task); current: %s" % ", ".join(rows) if rows else None


def summary(ctx, items=(), registry=None):
    plan = read(ctx)
    rows = []
    for code, row in sorted(plan["projects"].items()):
        open_items = [item["id"] for item in items if project_mod.item_code(ctx, item) == code
                      and item.get("phase") == row["phase"] and item.get("status") not in ("completed", "cancelled")]
        for name, lister in (registry.open_item_listers if registry else ()):     # the items of a todo a plugin owns
            try:
                owned = lister(ctx)
            except Exception as exc:  # noqa: BLE001  a list that fails is said, not taken as "nothing open"
                raise ValueError("plugin %s could not list the open items: %s: %s" % (name, type(exc).__name__, exc))
            open_items += [task for task in owned if task not in open_items
                           and phase_of(ctx, registry, task, None) == (code, row["phase"])]
        current = row["phases"].get(row["phase"]) or {}
        rows.append({"code": code, "name": row["name"], "status": row["status"], "phase": row["phase"],
                     "phases": len(row["phases"]), "phase_name": current.get("name", ""),
                     "done_when": current.get("done_when", ""), "open_items": open_items})
    return {"path": plan["path"], "exists": plan["exists"], "projects": rows, "errors": plan["errors"]}


def change(ctx, registry, code, phase=None, status=None, approval=None, seen=None, items=()):
    """Change one `Current Phase` or `Status` line. Without `approval` only the change is shown."""
    if (phase is None) == (status is None):
        raise ValueError("name one change: a phase or a status")
    plan = read(ctx)
    if not plan["exists"]:
        raise ValueError("there is no plan file: %s" % plan["path"])
    row = plan["projects"].get(code)
    bad = [error for error in plan["errors"] if error["project"] == code]
    if row is None or bad:
        raise ValueError("project %s cannot be read: %s" % (code, bad[0]["problem"] if bad else "it is not in the plan"))
    refused = []
    if phase is not None:
        if row["phases"] and phase not in row["phases"]:
            raise ValueError("there is no Phase %d" % phase)
        for name, check in registry.phase_checks:
            try:
                reason = check(ctx, code, row["phase"], phase)
            except Exception as exc:  # noqa: BLE001  a check that fails has not passed
                reason = "the check failed: %s: %s" % (type(exc).__name__, exc)
            if reason:
                refused.append("%s: %s" % (name, reason))
        field, value, number = "Current Phase", str(phase), row["phase_line"]
    else:
        if status not in STATUSES:
            raise ValueError("status is one of %s" % ", ".join(STATUSES))
        field, value, number = "Status", status, row["status_line"]
    path = Path(plan["path"])
    lines = path.read_bytes().splitlines(keepends=True)
    ending = b"\r\n" if lines[row["line"] - 1].endswith(b"\r\n") else b"\n"
    new = ("- %s: %s" % (field, value)).encode("utf-8")
    if number:
        old = lines[number - 1].rstrip(b"\r\n")
        lines[number - 1] = new + lines[number - 1][len(old):]
    else:
        old = b""
        if not lines[row["line"] - 1].endswith((b"\n", b"\r")):
            lines[row["line"] - 1] += ending
        lines.insert(row["line"], new + ending)
    out = {"project": code, "file": str(path), "before": old.decode("utf-8") or None, "after": new.decode("utf-8"),
           "sha256": plan["sha256"], "refused": refused, "applied": False,
           "open_items": summary(ctx, items, registry)["projects"] and next(
               (p["open_items"] for p in summary(ctx, items, registry)["projects"] if p["code"] == code), [])}
    if approval is None or refused:
        return out
    if seen != plan["sha256"]:
        raise ValueError("the plan file changed since it was shown: show the change again")
    if not str(approval).strip():
        raise ValueError("--approve takes the user's own words")
    fd, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    with os.fdopen(fd, "wb") as stream:
        stream.write(b"".join(lines))
    replace_atomic(temporary, str(path))
    log = ctx.state_dir / "plan" / "project-changes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"at": ctx.now.isoformat(), "project": code, "before": out["before"], "after": out["after"],
                                 "approval": approval}, ensure_ascii=False) + "\n")
    out["applied"] = True
    return out

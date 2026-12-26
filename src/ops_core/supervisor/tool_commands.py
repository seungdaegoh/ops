"""Commands the user types for attached skills they chose (`ops skill command`).

`setup` makes one command, `talk`; attached skills stay hidden behind it. The user may have some of them made into
commands of their own. Such a command still goes through talk (start and end, approval, usage records) and only fixes which
skill is used. A file Core did not make is never replaced or removed.
"""
import json
import os
import re
from pathlib import Path

from ops_core.supervisor.workspace import _MARKER, _write_if_changed

TOOLS = (".claude", ".agents")
_LINE = re.compile(r"^%s skill command for: (.+) -->$" % re.escape(_MARKER), re.MULTILINE)


def _pointer(ctx, tool, name):
    return ctx.root / tool / "skills" / name / "SKILL.md"


def _source(pointer):
    """The skill file this command of ours points at, or None for a file that is not ours."""
    if not pointer.is_file():
        return None
    found = _LINE.search(pointer.read_text(encoding="utf-8", errors="replace"))
    return Path(os.path.normpath(os.path.join(str(pointer.parent), found.group(1)))) if found else None


def add(ctx, skills, names):
    """`skills` are the attached ones (name, description, path). Returns (installed, conflicts)."""
    by_name = {}
    for skill in skills:
        by_name.setdefault(skill["name"], []).append(skill)
    for name in names:
        if name == "talk" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError("this name cannot be a command: %s" % name)
        if len(by_name.get(name, [])) != 1:
            raise ValueError("%s is not the name of one attached skill (see `skill list`)" % name)
    talk = ctx.state_dir / "skills" / "talk" / "SKILL.md"
    if not talk.is_file():
        raise ValueError("run `setup` first")
    installed, conflicts = [], []
    for name in names:
        skill = by_name[name][0]
        for tool in TOOLS:
            pointer = _pointer(ctx, tool, name)
            if pointer.exists() and _source(pointer) is None:
                conflicts.append(str(pointer))
                continue
            master = os.path.relpath(skill["path"], pointer.parent).replace(os.sep, "/")
            body = ("---\nname: %s\ndescription: %s\n---\n\n"
                    "%s skill command for: %s -->\n"
                    "The user chose the attached skill `%s` by typing its command. Read `%s` (from the workspace root) and follow it, and for this "
                    "request use that skill without asking which one: read it (`skill show %s`) and work by it, beginning "
                    "the step `%s` when a cycle declares that step.\n"
                    % (name, json.dumps(skill["description"] or name, ensure_ascii=False), _MARKER, master, name,
                       os.path.relpath(talk, ctx.root).replace(os.sep, "/"), name, name))
            _write_if_changed(pointer, body.encode("utf-8"))
            installed.append(str(pointer))
    return installed, conflicts


def listed(ctx):
    found = {}
    for tool in TOOLS:
        for pointer in sorted((ctx.root / tool / "skills").glob("*/SKILL.md")):
            source = _source(pointer)
            if source is not None:
                found.setdefault(pointer.parent.name, {"name": pointer.parent.name, "skill": str(source), "files": []})
                found[pointer.parent.name]["files"].append(str(pointer))
    return [found[name] for name in sorted(found)]


def remove(ctx, names=None, below=None):
    """Remove our commands: the named ones, or those whose skill is inside the folder `below`, or all of them."""
    removed = []
    for row in listed(ctx):
        if names and row["name"] not in names:
            continue
        if below is not None and not Path(row["skill"]).is_relative_to(Path(os.path.normpath(str(below)))):
            continue
        for path in map(Path, row["files"]):
            path.unlink()
            try:
                path.parent.rmdir()
            except OSError:
                pass   # the folder holds something else of the user's
            removed.append(str(path))
    return removed

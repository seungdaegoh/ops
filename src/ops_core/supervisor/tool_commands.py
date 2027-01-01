"""Commands the user types for attached skills they chose (`ops skill command`).

`setup` makes one command, `talk`; attached skills stay hidden behind it. The user may have some of them made into
commands of their own. Such a command still goes through talk (start and end, approval, usage records) and only fixes which
skill is used. A file Core did not make is never replaced or removed.
"""
import json
import os
import re
from pathlib import Path

from ops_core.plugin.store import PluginStore
from ops_core.supervisor.workspace import _MARKER, _write_if_changed, run_command, skill_link

TOOLS = (".claude", ".agents")
_DECLARED = re.compile(r"^%s declared command of plugin: (.+) -->$" % re.escape(_MARKER), re.MULTILINE)
_LINE = re.compile(r"^%s skill command for: (.+) -->$" % re.escape(_MARKER), re.MULTILINE)


def _pointer(ctx, tool, name):
    return ctx.root / tool / "skills" / name / "SKILL.md"


def _source(pointer):
    """The skill file this command of ours points at, or None for a file that is not ours."""
    if not pointer.is_file():
        return None
    found = _LINE.search(pointer.read_text(encoding="utf-8", errors="replace"))
    return Path(os.path.normpath(os.path.join(str(pointer.parent), found.group(1)))) if found else None


def add(ctx, skills, names, declared_by=None, failed=None):
    """`skills` are the attached ones (name, description, path). Returns (installed, conflicts).

    A file that cannot be written (a tool that guards its own folder) goes to `failed` when a list is given."""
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
            if declared_by:
                body += ("Begin it with `step begin talk --request \"/%s <the words typed after it>\"`: when that starts the step, do not begin "
                         "another one. `ops` may not be on PATH: run it from the workspace root as `%s`.\n" % (name, run_command(ctx)))
                body += "%s declared command of plugin: %s -->\n" % (_MARKER, declared_by)
            try:
                _write_if_changed(pointer, body.encode("utf-8"))
            except OSError:
                if failed is None:
                    raise
                failed.append(str(pointer))
                continue
            installed.append(str(pointer))
            try:
                linked, conflict = skill_link(ctx, pointer, skill["path"])
            except OSError as exc:
                if failed is None:
                    raise
                failed.append(exc.filename or str(pointer))
                continue
            if linked:
                installed.append(linked)
            if conflict:
                conflicts.append(conflict)
    return installed, conflicts


def declarer(pointer):
    """The plugin a command was made for by its declaration, or None for one the user asked for."""
    found = _DECLARED.search(Path(pointer).read_text(encoding="utf-8", errors="replace"))
    return found.group(1) if found else None


def sync(ctx, skills):
    """Make the commands the approved plugins declare, once their skills are attached; drop the ones no longer declared.

    A command the user asked for or a file of the user's is left as it is. Returns what was made, kept and held back.
    """
    plugins = PluginStore(ctx).read()["plugins"]
    wanted, held = {}, []
    for plugin in plugins:
        for name in plugin.get("commands") or []:
            if name not in (plugin.get("removed_commands") or []):
                wanted.setdefault(name, []).append(plugin["name"])
    attached = [item["name"] for item in skills]
    for name, owners in list(wanted.items()):
        if len(owners) > 1:
            held.append("%s: declared by %s; ask the user which one" % (name, ", ".join(sorted(owners))))
            del wanted[name]
        elif attached.count(name) != 1:
            held.append("%s: no single attached skill of that name" % name)
            del wanted[name]
    gone = []
    for row in listed(ctx):
        owners = [declarer(path) for path in row["files"]]
        if owners[0] and wanted.get(row["name"]) != [owners[0]]:
            gone.append(row["name"])
    removed = remove(ctx, gone) if gone else []
    made, kept, failed, missing = [], [], [], []
    existing = {row["name"]: declarer(row["files"][0]) for row in listed(ctx)}
    for name, (owner,) in sorted(wanted.items()):
        if name in existing and existing[name] is None:
            continue        # the user's own request made it
        before = len(failed)
        installed, conflicts = add(ctx, skills, [name], declared_by=owner, failed=failed)
        made += installed
        kept += conflicts
        if len(failed) > before:
            missing.append(name)
    out = {"made": made, "removed": removed, "kept_user_files": kept, "held": held}
    if failed:
        out["not_written"] = failed
        out["tell_user"] = ("These command files could not be written, so the command is not registered there. Tell the user, and "
                            "ask them to run this once in their own terminal, from the workspace root: `%s skill command add %s`"
                            % (run_command(ctx), " ".join(missing)))
    return out



def set_removed(ctx, names, removed):
    """Remember that the user removed (or asked again for) declared commands, so an update does not bring them back."""
    store = PluginStore(ctx)
    with store._locked() as data:
        for plugin in data["plugins"]:
            off = set(plugin.get("removed_commands") or [])
            mine = set(plugin.get("commands") or []) & set(names)
            off = off | mine if removed else off - mine
            if off or "removed_commands" in plugin:
                plugin["removed_commands"] = sorted(off)
        store._write(data)


def listed(ctx):
    found = {}
    for tool in TOOLS:
        for pointer in sorted((ctx.root / tool / "skills").glob("*/SKILL.md")):
            source = _source(pointer)
            if source is not None:
                found.setdefault(pointer.parent.name, {"name": pointer.parent.name, "skill": str(source), "files": [], "plugin": declarer(pointer)})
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
            linked, _ = skill_link(ctx, path, row["skill"], remove=True)
            if linked:
                removed.append(linked)
            path.unlink()
            try:
                path.parent.rmdir()
            except OSError:
                pass   # the folder holds something else of the user's
            removed.append(str(path))
    return removed

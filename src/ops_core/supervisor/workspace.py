"""Install Core skill masters and the single talk pointer, preserving user files."""
import hashlib
import json
import os
import shlex
import tempfile
from pathlib import Path

from ops_core.core.lock import replace_atomic
from ops_core.plan.owner import plan_location
from ops_core.plan.view import DEFAULT_VIEW
from ops_core.supervisor.skills import core_skill_root

_MARKER = "<!-- pointer made by ops;"
_LEGACY_MARKER = "<!-- pointer made by release-ops;"   # pointers written before the rename are still ours
_LINK_MARKER = "<!-- workspace skill link made by ops;"


def _ours(text):
    return _MARKER in text or _LEGACY_MARKER in text
_RETIRED_ENTRY_NAMES = ("supervise",)   # earlier names of the entry skill; reserved, never installed
# Internal procedures renamed in the target design: old name -> new name. Setup removes only Core's own copy of an old name.
_RETIRED_INTERNAL_NAMES = {"run": "execute-task", "wrap-up-run": "finalize-work",
                           "diagnose-run": "diagnose-work", "attach-stack": "manage-stack",
                           "create-extension": "manage-extension", "improve-extension-skill": "manage-extension"}


def selected_tools(tools):
    if tools == "auto":
        return ["claude", "agents"]
    selected = list(tools) if isinstance(tools, (list, tuple)) else [tools]
    invalid = set(selected) - {"claude", "agents"}
    if invalid:
        raise ValueError("unsupported agent tool: %s" % sorted(invalid)[0])
    return selected


def initialize_workspace(ctx, tools="auto"):
    """Copy bundled skill sources to the state directory and install talk pointers.

    Existing unowned tool skills are never overwritten. Internal skills are only
    copied to the state directory and are never exposed as tool pointers.
    """
    state_skills = ctx.state_dir / "skills"
    source_root = core_skill_root()
    manifest = state_skills / ".reference-hashes.json"
    previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    references = list(source_root.rglob("references/*.md"))
    hashes = {}
    for source in references:
        relative = source.relative_to(source_root)
        key = relative.as_posix()
        content = source.read_bytes()
        target = state_skills / relative
        hashes[key] = hashlib.sha256(content).hexdigest()
        if target.exists():
            existing = hashlib.sha256(target.read_bytes()).hexdigest()
            if existing != hashes[key] and existing != previous.get(key):
                raise ValueError("supporting instruction differs at %s; preserve it and resolve the conflict before setup" % target)
    for source in source_root.rglob("SKILL.md"):
        relative = source.relative_to(source_root)
        _write_if_changed(state_skills / relative, source.read_bytes())
    # Supporting instructions are addressed relative to their owning skill.
    for source in references:
        relative = source.relative_to(source_root)
        target = state_skills / relative
        _write_if_changed(target, source.read_bytes())
    _write_if_changed(manifest, json.dumps(hashes, sort_keys=True, indent=2).encode("utf-8"))

    selected = selected_tools(tools)
    _remove_retired_entry(ctx, state_skills, selected)
    retired_internal = _remove_retired_internal(state_skills)
    master = state_skills / "talk" / "SKILL.md"
    digest = hashlib.sha256(master.read_bytes()).hexdigest()
    command = run_command(ctx)
    installed, conflicts = [], []
    for tool in selected:
        pointer = ctx.root / ("." + tool) / "skills" / "talk" / "SKILL.md"
        if pointer.exists() and (not pointer.is_file() or not _ours(pointer.read_text(encoding="utf-8", errors="replace"))):
            conflicts.append(str(pointer))
            continue
        from_root = os.path.relpath(master, ctx.root).replace(os.sep, "/")
        body = ("---\nname: talk\n%s\n---\n\n"
                "%s master: %s sha256: %s -->\n"
                "Read and follow this Core skill source, `%s` from the workspace root, including its internal procedure "
                "references. "
                "Internal procedures are not separate agent skills.\n"
                "`ops` in that source may not be on PATH. In this workspace, run it from the workspace root as "
                "`%s`.\n" % (_description(master), _MARKER, from_root, digest[:16], from_root, command))
        _write_if_changed(pointer, body.encode("utf-8"))
        installed.append(str(pointer))
    return {"state_skills": str(state_skills), "master": str(master), "pointers": installed, "conflicts": conflicts,
            "retired_internal": retired_internal}


def _quoted(path):
    return '"%s"' % path if " " in path else path


def _description(master):
    """The master's own `description:` line. The agent tool picks a skill by it, so the pointer must not shorten it."""
    for line in master.read_text(encoding="utf-8").splitlines():
        if line.startswith("description:"):
            return line
    raise ValueError("no description line in %s" % master)


def run_command(ctx):
    """How `ops` is run from the workspace root; written into the pointers because `ops` may not be on PATH."""
    launcher = Path(__file__).resolve().parents[3] / "run.py"
    return "%s %s --root ." % ("python" if os.name == "nt" else "python3", _quoted(os.path.relpath(launcher, ctx.root).replace(os.sep, "/")))


def plan_workspace(ctx):
    """The ancestor an agent can open to see both the configured plan and this Ops workspace."""
    chosen = plan_location(ctx.config)
    if chosen:
        plan = (ctx.root / Path(chosen).expanduser()).resolve()
        if plan.name == DEFAULT_VIEW and plan.parent in ctx.root.parents:
            return plan.parent
    return None


def _link_marker(root, ctx):
    return "%s workspace: %s -->" % (_LINK_MARKER, ctx.root.relative_to(root).as_posix())


def skill_link(ctx, pointer, master, *, remove=False):
    """Expose an installed pointer at the plan workspace. Keep files belonging to users or other workspaces."""
    root = plan_workspace(ctx)
    if root is None:
        return None, None
    relative = pointer.relative_to(ctx.root)
    target = root / relative
    marker = _link_marker(root, ctx)
    # Never follow a symlink in another workspace's agent directories.
    if any(path.is_symlink() for path in (target, *target.parents) if path.is_relative_to(root) and path != root):
        return None, str(target)
    if target.exists():
        if not target.is_file() or marker not in target.read_text(encoding="utf-8", errors="replace").splitlines():
            return None, str(target)
        if remove:
            target.unlink()
            return str(target), None
    if remove:
        return None, None

    name = pointer.parent.name
    work = ctx.root.relative_to(root).as_posix()
    cd = _quoted(work) if os.name == "nt" else shlex.quote(work)
    body = (
        "---\nname: %s\n%s\n---\n\n%s\n"
        "Read and follow the installed skill instructions at `%s` and the original skill at `%s`. "
        "These paths are relative to the open workspace.\n"
        "In the installed instructions, workspace-relative paths are based on `%s`. "
        "Run its Ops commands from the open workspace with `cd %s && %s` followed by the arguments.\n"
        % (name, _description(pointer), marker, pointer.relative_to(root).as_posix(),
           os.path.relpath(master, root).replace(os.sep, "/"), work, cd, run_command(ctx))
    )
    _write_if_changed(target, body.encode("utf-8"))
    return str(target), None


def _write_if_changed(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == content:
        return
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        replace_atomic(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _remove_retired_entry(ctx, state_skills, selected):
    """Drop what Core itself installed under a retired entry name. Pointers without Core's marker are never touched."""
    for name in _RETIRED_ENTRY_NAMES:
        stale = state_skills / name
        if stale.is_dir():   # Core's own copy in the state folder
            for path in sorted(stale.rglob("*"), reverse=True):
                path.unlink() if path.is_file() else path.rmdir()
            stale.rmdir()
        for tool in selected:
            pointer = ctx.root / ("." + tool) / "skills" / name / "SKILL.md"
            if pointer.is_file() and _ours(pointer.read_text(encoding="utf-8", errors="replace")):
                pointer.unlink()
                try:
                    pointer.parent.rmdir()
                except OSError:
                    pass   # the folder holds something else of the user's


def _remove_retired_internal(state_skills):
    """Drop Core's own copy of an internal procedure under an old name, so an update leaves one name per procedure.

    A file counts as Core's own only when its first line is the header Core wrote for that name; any other file,
    and any other file in that folder, stays where it is.
    """
    removed = []
    for old, new in _RETIRED_INTERNAL_NAMES.items():
        folder = state_skills / "internal" / old
        master = folder / "SKILL.md"
        if not master.is_file() or not (state_skills / "internal" / new / "SKILL.md").is_file():
            continue
        first = master.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
        if first != ["# Internal procedure: %s" % old]:
            continue
        master.unlink()
        try:
            folder.rmdir()
        except OSError:
            pass   # the folder holds something else of the user's
        removed.append(old)
    return removed

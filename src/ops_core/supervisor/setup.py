"""Create the ops workspace files described by DESIGN.md §10.1."""
import json
import os
import tempfile
from pathlib import Path

from ops_core.core.lock import replace_atomic
from ops_core.core.paths import DEFAULT_STATE_DIR_NAME, ENV, _owned_ops
from ops_core.ledger import user_time
from ops_core.plan.owner import plan_owner
from ops_core.plan.store import PlanStore
from ops_core.plan.view import _MARKER, sync_view
from ops_core.supervisor import instructions, tool_commands
from ops_core.supervisor.workspace import initialize_workspace, plan_workspace, selected_tools, skill_link


_CONFIG_TEMPLATE = {
    "timezone": "UTC",
    "limits": {"cwt_m": 100, "execution_hours": None},
    "daily_limits": {"cwt_m": None, "execution_hours": None},
    "user_time": {key: user_time.DEFAULTS[key] for key in ("daily_minutes", "weekly_minutes")},
    "extensions": ["ops_core.extensions.conversation_logs",        # person time follows presence when a conversation log exists
                   "ops_core.extensions.usage_logs"],              # tokens and AI time of the agent tools used here
}


class SetupConflict(ValueError):
    pass


def setup_workspace(root, ctx, tools="auto", state_dir=None, view=None, environ=None, add_instructions=False):
    """Initialize a workspace without replacing any existing user files.

    A pre-existing unowned ``ops/`` is treated as user data. The caller may
    explicitly select another state directory; it is then saved to ``ops.json``
    so future commands keep using the same location.
    """
    root = Path(root).resolve()
    environ = os.environ if environ is None else environ
    config_path = root / "ops.json"
    config_exists = config_path.is_file()

    configured = state_dir or ctx.config.get("state_dir") or environ.get(ENV)
    if configured:
        chosen = configured
        chosen = Path(chosen).expanduser()
        if not chosen.is_absolute():
            chosen = root / chosen
        chosen = chosen.resolve()
    else:
        default = root / DEFAULT_STATE_DIR_NAME
        chosen = ctx.state_dir.resolve() if ctx.state_dir.exists() and ctx.state_dir.resolve() != default else default

    default = root / DEFAULT_STATE_DIR_NAME
    checkout_state = chosen == default and _is_core_checkout(default)
    if chosen == default and default.exists() and not _owned_ops(default) and not checkout_state:
        raise SetupConflict(
            "ops_core/ already exists and is not marked as ops state; "
            "preserve it and rerun setup with --state-dir <another-directory>"
        )
    if state_dir and config_exists:
        current = ctx.config.get("state_dir")
        current_path = Path(current).expanduser() if current else None
        if current_path and not current_path.is_absolute():
            current_path = root / current_path
        if current_path is None and chosen == default == ctx.state_dir.resolve():
            current_path = default
        if not current_path or current_path.resolve() != chosen:
            raise SetupConflict("ops.json already exists; set state_dir there before using --state-dir")
    if chosen.exists() and not _owned_ops(chosen):
        try:
            nonempty = next(chosen.iterdir(), None) is not None
        except NotADirectoryError:
            nonempty = True
        if nonempty and not checkout_state:
            raise SetupConflict("selected state directory exists and is not owned by ops: %s" % chosen)

    config = dict(_CONFIG_TEMPLATE)
    if config_exists:
        config = None
    else:
        config["project"] = {"name": root.name}      # the folder name is the first guess; the user can add a `code` and a `target`
    if config is not None and state_dir:
        try:
            config["state_dir"] = chosen.relative_to(root).as_posix()
        except ValueError:
            config["state_dir"] = str(chosen)

    view_path = Path(view).expanduser() if view else None
    if view_path and not view_path.is_absolute():
        view_path = root / view_path
    if view_path:
        view_path = view_path.resolve()
        if config is not None:
            view_value = Path(os.path.relpath(view_path, root)).as_posix()
            config["plan"] = {"view": view_value}
        else:
            current_view = (ctx.config.get("plan") or {}).get("view")
            if not current_view:
                raise SetupConflict("ops.json already exists; set plan.view there before using --view")
            current_path = Path(current_view).expanduser()
            if not current_path.is_absolute():
                current_path = root / current_path
            if current_path.resolve() != view_path:
                raise SetupConflict("ops.json plan.view does not match --view")

    configured_view = (ctx.config.get("plan") or {}).get("view")
    effective_view = view_path
    if effective_view is None and configured_view:
        effective_view = Path(configured_view).expanduser()
        if not effective_view.is_absolute():
            effective_view = root / effective_view
        effective_view = effective_view.resolve()
    chosen_file = (ctx.config.get("plan") or {}).get("file")
    if effective_view is None and chosen_file:
        effective_view = (root / Path(chosen_file).expanduser()).resolve()
    if effective_view is None:
        effective_view = root / "todo.md"
    owner = plan_owner(ctx.config)
    own_file = chosen_file and effective_view == (root / Path(chosen_file).expanduser()).resolve()
    if not owner and not own_file and effective_view.exists():
        existing_view = effective_view.read_text(encoding="utf-8", errors="replace")
        if _MARKER not in existing_view:
            raise SetupConflict(
                "plan view already exists and is not marked as ops output; "
                "preserve it and rerun setup with --view <another-path>"
            )

    if config is not None:
        _create_json(config_path, config)

    state_root = chosen
    state_root.mkdir(parents=True, exist_ok=True)
    for name in ("autonomy", "work", "user-time", "solving"):
        (state_root / name).mkdir(exist_ok=True)
    marker = state_root / "attached.json"
    if not marker.exists():
        _create_json(marker, {"owner": "release-ops", "schema_version": 1, "stacks": []})
    state_readme = state_root / "README.md"
    if not state_readme.exists():
        _create_text(state_readme, _STATE_README)

    # Context is built before setup from the loaded config. Honor the explicit
    # state choice for this operation and ensure future commands use it.
    if ctx.state_dir.resolve() != state_root:
        from dataclasses import replace
        ctx = replace(ctx, state_dir=state_root)
    if view_path and ctx.config.get("plan") is None:
        from dataclasses import replace
        from ops_core.core.config import Config, deep_merge
        data = deep_merge(ctx.config.data, {"plan": {"view": Path(os.path.relpath(view_path, root)).as_posix()}})
        ctx = replace(ctx, config=Config(data, ctx.config.sources))
    view_result = sync_view(ctx, PlanStore(ctx).list(), path=effective_view)
    skill_tools = [] if tools == "none" else tools
    skills = initialize_workspace(ctx, skill_tools)
    notes = instructions.install(root, add_instructions) if skill_tools else {"written": [], "waiting": [], "unreadable": []}
    ancestor = plan_workspace(ctx) if skill_tools else None
    if ancestor:
        pointers = [(path, skills["master"]) for path in skills["pointers"]]
        selected = {"." + tool for tool in selected_tools(skill_tools)}
        pointers.extend((path, row["skill"]) for row in tool_commands.listed(ctx) for path in row["files"]
                        if Path(path).relative_to(root).parts[0] in selected)
        skills["not_written"] = []
        for path, master in pointers:
            try:
                installed, conflict = skill_link(ctx, Path(path), master)
            except OSError as exc:
                skills["not_written"].append(str(exc))
                continue
            if installed:
                skills["pointers"].append(installed)
            if conflict:
                skills["conflicts"].append(conflict)
    return {
        "root": str(root),
        "state_dir": str(state_root),
        "config_created": config is not None,
        "todo_path": str(effective_view),
        "todo_created": view_result["written"],
        "todo_conflict": view_result["conflict"],
        "plan_owner": owner,
        "skill_workspace": str(ancestor) if ancestor else None,
        "skills": skills,
        "instructions": notes,
    }


def _is_core_checkout(path):
    """Allow the explicit layout where the Core checkout itself is ``<root>/ops``."""
    path = Path(path)
    if not (path / ".git").exists() or not (path / "src" / "ops_core" / "cli.py").is_file():
        return False
    try:
        entry = (path / "run.py").read_text(encoding="utf-8")
    except OSError:
        return False
    return "ops_core" in entry


_STATE_README = """# Ops state

This directory is managed by ops. It stores plans, work records,
usage ledgers, time records, attached stacks, and internal skill sources.
Keep project source code and attached stack sources outside this directory.
"""


def _create_json(path, value):
    _create_text(path, json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def _create_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        # Creation is exclusive: never replace a file created by the user.
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

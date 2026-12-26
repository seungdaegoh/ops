"""A work that makes a result is completed only with a pass record of `step verify` whose files are still the same.

Nothing is checked again here; the record is read. It guards every way to a completion: `step end`, `work finish` and a plan
item saved as completed. Closing a work as failed or abandoned never needs a pass.
"""
from datetime import datetime
from pathlib import Path

from ops_core.core.files import iter_files
from ops_core.ledger import user_time
from ops_core.ext.roles import applies
from ops_core.ledger import gate
from ops_core.supervisor import role_gate, rounds
from ops_core.work import trace
from ops_core.work.record import RecordError


def _made_output(ctx, store, state):
    """Whether this conversation made a file: it has a checked round, or its output folder holds a file written since it began."""
    events = store.read_events(state["work_id"])
    if rounds.verdicts(events):
        return True
    since = datetime.fromisoformat(state["started_at"]).timestamp() - 1
    root = Path(ctx.root).resolve()
    for event in events:
        if not str(event.get("note", "")).startswith("output folder: "):
            continue
        for ref in event.get("refs") or []:
            folder = Path(ref).resolve()
            if not root.is_relative_to(folder) and folder.is_dir():
                if any(path.stat().st_mtime >= since for path in iter_files(folder, skip=ctx.state_dir)):
                    return True
    return False


def needs_pass(ctx, registry, store, state):
    """Autonomous steps make a result. A conversation needs a pass only when a plugin checks that step and the conversation made
    a file. A nested work is judged with its parent."""
    if state["parent_work_id"]:
        return False
    step = state["entrypoint"]
    kind = user_time.declared_kind(user_time.deep_settings(ctx), registry, step, strict=False)
    if kind == "autonomous":
        return True
    checked = (rounds.plugin_versions(registry, step)
               or any(applies(plugin["steps"], step) for plugin in registry.broken_plugins))
    return bool(kind == "attended" and checked and _made_output(ctx, store, state))


def _skipped_roles(ctx, registry, store, state):
    """The diagnosis a conversation was asked for, or the report of a work that made a result."""
    events = store.read_events(state["work_id"])
    step = state["entrypoint"]
    if state.get("diagnoses") and not rounds.verdicts(events) and user_time.declared_kind(
            user_time.deep_settings(ctx), registry, step, strict=False) == "attended":
        about = state["diagnoses"]["work_id"]
        wanted = ["diagnose-work"]
        if any(e.get("compare") for e in events):
            wanted.append("solve-problem")
        if gate.spent(ctx, registry):       # no role can be dispatched then, so none is waited for
            return []
        rows = role_gate.missing(registry, store.load(about)["entrypoint"] if about else "work", events, wanted)
        had = {procedure for procedure, _ in role_gate.collected(events)}
        if "solve-problem" in wanted and "solve-problem" not in had and not any(r.startswith("solve-problem") for r in rows):
            rows.append("solve-problem")      # asked to compare: recorded also when no plugin brings the method
        return rows
    done = rounds.verdicts(events)
    if done and done[-1]["verdict"] == "pass" and needs_pass(ctx, registry, store, state):
        return role_gate.missing(registry, step, role_gate.since_last_check(events), ["finalize-work"])
    return []


def refusal(ctx, registry, store, work_id):
    """Why this work must not be completed now, or None."""
    state = store.load(work_id)
    if state.get("pending_role"):
        return "collect the pending role results with step collect before completion"
    try:
        skipped = _skipped_roles(ctx, registry, store, state)
    except ValueError as exc:          # a changed skill is not a reason to go on without it
        return str(exc)
    if skipped:
        return role_gate.ask(skipped)
    if trace.missing(store, work_id):
        return ("%s has no record of the instructions it followed: read the skill it works by with `skill show <name> --work %s`, "
                "then end it again" % (work_id, work_id))
    if not needs_pass(ctx, registry, store, state):
        return None
    step = state["entrypoint"]
    broken = rounds.broken_reasons(registry, step)
    if broken:
        return "%s. Show the user, who approves it again (`plugin add`) or has it removed (`plugin remove`)" % "; ".join(broken)
    how = "check the result against its criteria and run `step verify %s --criteria met|unmet`" % step
    done = rounds.verdicts(store.read_events(work_id))
    if not done:
        return "%s has no check of its result: %s" % (work_id, how)
    last = done[-1]
    if last["verdict"] != "pass":
        if last["next"].get("outcome") == "failed":
            return "%s used all its rounds or the budget without a pass: close it as failed" % work_id
        return "the last check of %s did not pass: do what its `next` says (%s), then %s" % (work_id, last["next"]["procedure"], how)
    if [{key: row.get(key) for key in ("name", "sha256")} for row in last["plugins"]] != rounds.plugin_versions(registry, step):
        return "the plugins changed since %s passed: %s" % (work_id, how)
    for row in last["artifacts"]:
        path = rounds.locate(ctx, row["path"])
        if not path.is_file() or rounds.sha256_of(path) != row["sha256"]:
            return "%s changed since %s passed: %s" % (row["path"], work_id, how)
    return None


def item_refusal(ctx, registry, store, work_ids):
    """Why a plan item with these works must not become completed, or None. Its newest result-making work decides; one that was
    already completed went through `refusal` when it was closed."""
    states = []
    for work_id in work_ids:
        try:
            states.append(store.load(work_id))
        except RecordError:       # a work of another device: its record is not here, so it says nothing
            continue
    states = sorted((s for s in states if needs_pass(ctx, registry, store, s)), key=lambda s: (s["started_at"], s["work_id"]))
    if not states or states[-1]["status"] == "completed":
        return None
    if states[-1]["status"] in ("running", "paused"):
        return refusal(ctx, registry, store, states[-1]["work_id"])
    return "its last work %s ended as %s: run the item again and let the result pass first" % (states[-1]["work_id"], states[-1]["status"])

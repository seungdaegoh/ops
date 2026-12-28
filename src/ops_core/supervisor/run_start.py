"""Whether a run that was only shown may start now.

A plan that was shown waits (`waiting`) until the user asks for it, the waiting time of `run_start.auto_after_minutes` passes,
or a batch of the server runs it. The state and the hash of the plan are kept in the state folder, so the answer does not rest
on what the agent remembers. Ops starts nothing itself: it says what to tell the user and refuses a start that has no ground.
"""
import fnmatch
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from ops_core.core import tz
from ops_core.core.lock import replace_atomic

BATCH_FILE = "/etc/ops/batch.json"
BATCH_TIMES = ("09:30", "22:00")
ASK = "Shall I start now?"


def _path(ctx):
    return ctx.state_dir / "run-start.json"


def load(ctx):
    try:
        return json.loads(_path(ctx).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _save(ctx, plans):
    path = _path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(plans, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    replace_atomic(str(temporary), str(path))


def _digest(ctx, plan):
    file = Path(ctx.root) / plan
    return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None


def auto_minutes(ctx):
    block = ctx.config.data.get("run_start") or {}
    value = block.get("auto_after_minutes") if isinstance(block, dict) else block
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("run_start.auto_after_minutes must be a whole number of 1 or more, got %r" % (value,))
    return value


def batch(ctx):
    """("", next time) when this workspace is in the batch, (reason, None) when the file is wrong, None when it is not."""
    file = Path(os.environ.get("OPS_BATCH_CONFIG") or BATCH_FILE)
    if not file.is_file():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        name, workspaces = data["timezone"], data["workspaces"]
        times = data.get("times", list(BATCH_TIMES))
        if not isinstance(workspaces, list) or not workspaces or not all(isinstance(w, str) for w in workspaces):
            raise ValueError("workspaces is a list of paths")
        if not isinstance(times, list) or not times:
            raise ValueError("times is a list of HH:MM")
        zone = tz.zone(name, ctx.config.get("fixed_zones"))
        clock = []
        for value in times:
            at = datetime.strptime(value, "%H:%M")
            clock.append((at.hour, at.minute))
    except KeyError as exc:
        return "%s is missing or unknown" % exc, None
    except (ValueError, TypeError, OSError) as exc:
        return str(exc), None
    here = Path(ctx.root).resolve().as_posix().split("/")
    for pattern in workspaces:
        parts = pattern.rstrip("/").split("/")
        if len(parts) == len(here) and all(fnmatch.fnmatchcase(h, p) for h, p in zip(here, parts)):
            break
    else:
        return None
    local = ctx.now.astimezone(zone)
    later = [local.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=d) for d in (0, 1) for h, m in clock]
    return "", min(t for t in later if t > local)


def offer(ctx, step, plan=None):
    """The plan of `step` was shown: it waits now. Returns what to ask; a plan shown again replaces the one that waited."""
    digest = _digest(ctx, plan) if plan else None
    if plan and digest is None:
        raise ValueError("the plan %s is not a file of this workspace" % plan)
    minutes = auto_minutes(ctx) if plan else None      # without the plan's file nothing starts by itself
    entry = {"plan": str(plan) if plan else None, "sha256": digest, "state": "waiting", "offered_at": ctx.now.isoformat()}
    out = {"step": step, "plan": entry["plan"], "state": "waiting", "say": ASK}
    if minutes:
        due = ctx.now + timedelta(minutes=minutes)
        entry["due_at"] = due.isoformat()
        at = due.astimezone().strftime("%H:%M")      # the clock of this machine, not the time zone of the budget
        out.update(auto_after_minutes=minutes, due_at=entry["due_at"],
                   say="%s Without an answer it starts by itself in %d minutes (%s)." % (ASK, minutes, at),
                   only_after="Say the automatic start only after you scheduled it for that time. When you cannot schedule, say "
                              "\"%s\" and why it cannot start by itself." % ASK,
                   when_due="step begin %s --auto" % step)
    elif plan:
        found = batch(ctx)
        if found and found[0]:
            out["say"] = "%s (The batch settings are wrong: %s.)" % (ASK, found[0])
        elif found:
            when = found[1]
            day = "today" if when.date() == ctx.now.astimezone(when.tzinfo).date() else "tomorrow"
            entry["batch_at"] = when.isoformat()
            out["say"] = "%s Without an answer it runs in the batch %s at %s (%s)." % (ASK, day, when.strftime("%H:%M"), when.tzname())
    out["on_yes"] = 'step begin %s --requested "<the user\'s words>"' % step
    out["on_cancel"] = "run cancel --step %s" % step
    plans = load(ctx)
    plans[step] = entry
    _save(ctx, plans)
    return out


def _settle_others(plans, step, state):
    """The same plan may wait under more than one step. Once one of them is answered, none of the others waits."""
    plan = plans[step]["plan"]
    for name, entry in plans.items():
        if plan and name != step and entry["plan"] == plan and entry["state"] == "waiting":
            entry.update(state=state, with_step=step)


def cancel(ctx, step):
    plans = load(ctx)
    if plans.get(step, {}).get("state") != "waiting":
        raise ValueError("no plan of step %r is waiting" % step)
    plans[step]["state"] = "canceled"
    _settle_others(plans, step, "canceled")
    _save(ctx, plans)
    return {"step": step, "state": "canceled"}


def refusal(ctx, step, requested=None, auto=False, batch_run=False):
    """Why this autonomous step may not start now, or None. Without a plan that was shown nothing is held."""
    entry = load(ctx).get(step)
    if not (auto or batch_run):
        if requested and requested.strip():
            return None
        if entry and entry["state"] == "waiting":
            return ("a plan of step %r was shown and not answered. Ask the user; on their yes add --requested \"<their words>\"" % step)
        if entry and entry["state"] == "canceled":
            return "the plan of step %r was cancelled. Start it only when the user asks (--requested \"<their words>\")" % step
        return None
    if not entry or entry["state"] != "waiting":
        return "no plan of step %r is waiting (%s)" % (step, entry["state"] if entry else "none was shown")
    if not entry["plan"]:
        return "the plan was not recorded as a file: ask the user"
    if _digest(ctx, entry["plan"]) != entry["sha256"]:
        return "the plan %s changed after it was shown: show it again" % entry["plan"]
    if auto:
        if not auto_minutes(ctx) or "due_at" not in entry:
            return "this plan does not start by itself"
        if ctx.now < datetime.fromisoformat(entry["due_at"]) - timedelta(seconds=60):
            return "too early: it starts by itself at %s" % entry["due_at"]
        return None
    found = batch(ctx)
    if auto_minutes(ctx) or not found or found[0]:
        return "this workspace's plan does not run in a batch"
    return None


def started(ctx, step, by, words=None):
    """The waiting or cancelled plan of this step was started: it is not started by itself again."""
    plans = load(ctx)
    entry = plans.get(step)
    if not entry or entry["state"] == "started":
        return
    entry.update(state="started", by=by, started_at=ctx.now.isoformat())
    if words:
        entry["words"] = words
    _settle_others(plans, step, "started")
    _save(ctx, plans)


def after_planning(ctx, registry, step, reports=()):
    """A planning step of a declared use case ended: the plan it made waits for the step that follows it."""
    for cycle in registry.cycles:
        if cycle.builtin:
            continue
        for here, following in zip(cycle.steps, cycle.steps[1:]):
            if here.name == step and here.kind == "attended" and following.kind == "autonomous":
                files = [p for p in (reports or []) if (Path(ctx.root) / p).is_file()]
                return offer(ctx, following.name, files[0] if files else None)
    return None

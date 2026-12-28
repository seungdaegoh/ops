"""`step begin|end|check` (`step verify` is in rounds.py): the thin commands that keep the order and the accounting of one step in Core code.

The agent still decides what to do inside a step. These commands only apply what a step declares: the person-time rule of its
kind, one work record, and the closing accounting. Core never reads the content of the work.

Exit codes follow `time`: 0 go, 3 time limit reached (save and leave), 4 near the limit (ask the person, run `time ack`, begin
again), 1 refused or incomplete (see the message), 2 usage error / nothing to close.
"""
import contextlib
import io
import json
import sys
from datetime import datetime, timedelta

from ops_core.ext import attention
from ops_core.ledger import gate, user_time
from ops_core.plan import PlanStore, phases, project, sync_view
from ops_core.plan.order import waiting_reasons
from ops_core.plan.owner import plan_owner
from ops_core.supervisor import completion, entries, means as means_files, rounds, run_limit, run_start
from ops_core.supervisor.service import begin_step, finish_step
from ops_core.supervisor.skills import check_methods, delivered, internal_skill_names, internal_skill_path, with_methods
from ops_core.work import record, trace


# as old as a run lock may get: a work left open longer than this no longer counts as running
RUNNING = timedelta(hours=2)


def _seal_running(ctx, registry, store):
    """While an autonomous step is at work, what changed the watched files is that step, not the person: take the files as
    they are before another step starts, so that the change is not charged as person time."""
    settings = user_time.deep_settings(ctx)
    for state in store.all_states():
        if (state["status"] == "running" and ctx.now - datetime.fromisoformat(state["last_event_at"]) < RUNNING
                and user_time.declared_kind(settings, registry, state["entrypoint"], strict=False) == "autonomous"):
            user_time.run(ctx, registry, "seal", state["entrypoint"])
            return


def _store(ctx, registry):
    return record.Store(ctx, registry)


def _say(result):
    for line in result.err:
        print(line, file=sys.stderr)
    return list(result.out)


def begin(ctx, registry, step, tasks=(), title=None, mode=None, retry_of=None, reason=None, diagnose=None, means=None,
          entry=None, compare=False, requested=None, auto=False, batch=False):
    """Declared? -> the time rule of its kind -> a work record (an open twin is reused). Prints one JSON object.

    `retry_of` names a finished work that is tried again: it gets a new work linked to it, with the reason and the attempt
    number. An open (also paused) work is not retried but continued under its own id.

    `diagnose` ("" or the id of the work that failed) makes finding the cause the first step: in a conversation to answer why,
    in an autonomous step to solve the problem. `compare` (a conversation asked to compare ways to fix it) adds the solving
    role after the cause; nothing is changed."""
    try:
        kind = user_time.declared_kind(user_time.deep_settings(ctx), registry, step)
    except ValueError as exc:
        print("ops: %s" % exc, file=sys.stderr)
        return 1
    if kind is None:
        print("ops: step %r is not declared by a cycle or by the user_time settings" % step, file=sys.stderr)
        return 1
    store = _store(ctx, registry)
    tasks = list(tasks or [])
    about_step = step          # whose plugins bring the methods: the step itself, or that of the work asked about
    try:
        if compare and (diagnose is None or kind != "attended"):
            raise ValueError("--compare goes with `step begin talk --diagnose`: it only compares ways to fix it")
        if kind != "attended":
            over = gate.spent(ctx, registry)
            if over:
                raise ValueError("%s. Tell the user; a limit is changed only by them" % "; ".join(over))
        if (requested or auto or batch) and kind == "attended":
            raise ValueError("--requested, --auto and --batch start an autonomous step")
        if entry and kind != "attended":
            requested = requested or entry.get("request")
        if kind != "attended" and not any(s["entrypoint"] == step and s["status"] in record.OPEN_STATUSES
                                          for s in store.all_states()):        # work that is going on is not asked about again
            held = run_start.refusal(ctx, step, requested, auto, batch)
            if held:
                raise ValueError(held)
        if means:
            if kind == "attended":
                raise ValueError("--means is for a step that makes a result")
            if not means_files.files_of(ctx.root, means, rounds.protected_paths(ctx, registry)):
                raise ValueError("means contains no files")
        if diagnose:
            _problem_step(ctx, registry, store, step, kind, diagnose)
        if kind == "attended" and diagnose is not None:
            about_step = store.load(diagnose)["entrypoint"] if diagnose else "work"
        if diagnose is not None or kind != "attended":
            check_methods(registry, about_step)
    except (ValueError, record.RecordError) as exc:
        print("ops: not started. %s" % exc, file=sys.stderr)
        return 1
    retry = None
    if retry_of or reason:
        try:
            retry, tasks = _retry_of(store, step, tasks, retry_of, reason)
        except record.RecordError as exc:
            print("ops: not started. %s" % exc, file=sys.stderr)
            return 1
    if kind != "attended":      # talking about an item is how it gets cleared; running it needs that first
        try:
            held = _not_cleared(ctx, tasks) + _other_phase(ctx, registry, tasks)
        except (OSError, ValueError) as exc:
            held = [str(exc)]
        if held:
            print("ops: not started. %s" % "; ".join(held), file=sys.stderr)
            return 1
    wants_target = kind != "attended" or bool(tasks)     # a plain conversation produces no output folder
    items = _items_of(ctx, tasks) if wants_target else []
    if wants_target:
        try:
            target = project.target_for(ctx, items)
            if target.exists() and not target.is_dir():
                raise ValueError("the target %s exists and is not a folder" % target)
        except ValueError as exc:
            print("ops: not started. %s" % exc, file=sys.stderr)
            return 1
    _seal_running(ctx, registry, store)
    timed = user_time.run(ctx, registry, "start" if kind == "attended" else "call", step, mode)
    messages = _say(timed)
    out = {"step": step, "kind": kind, "started": False, "work_id": None, "reused": False, "messages": messages}
    if timed.code != 0:       # 3: limit reached, 4: near the limit. No work is started; the messages say what to do.
        out["exit"] = timed.code
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return timed.code
    with record.start_lock(store):
        try:
            work_id, reused = record.start_work(store, step, tasks, ctx.now, title=title or "", retry=retry)
        except record.RecordError as exc:
            print("ops: not started. %s" % exc, file=sys.stderr)
            return 1
    if reused == "paused":      # the same execution goes on: the pause is not working time
        store.append(work_id, {"event_type": "resume", "at": record.iso(ctx.now)}, guard=lambda st: st["status"] == "paused")
    if work_id and retry:
        state = store.load(work_id)
        out.update(retry_of=state["retry_of"], attempt_no=state["attempt_no"])
    if work_id and means:
        events = store.read_events(work_id)
        if rounds.verdicts(events) and rounds.declared_means(events) != list(means):
            out["messages"].append("%s already has checked rounds: its means stay as they were declared" % work_id)
        else:
            store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now),
                                   "note": "means declared", "refs": [], "means_paths": list(means)})
    out.update(started=True, work_id=work_id, reused=bool(reused))
    if kind != "attended" and work_id and not reused:
        by = "auto" if auto else "batch" if batch else "request"
        run_start.started(ctx, step, by, requested)
        if requested:
            store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now), "note": "started because the user asked: %s" % requested})
    if kind != "attended" and not tasks:
        note = phases.active_note(ctx)
        if note:
            out["messages"].append(note)
    if wants_target and work_id:
        out.update(_make_target(ctx, store, work_id, items, reused))
    if work_id:
        _link_plan_items(ctx, work_id, tasks)
    if work_id and kind != "attended":      # the code says what comes first, also when an open work is continued
        events = store.read_events(work_id)
        if diagnose is not None and rounds.problem_of(events) is None:
            if rounds.verdicts(events):
                out["messages"].append("%s already has checked rounds: it goes on as it began, without --diagnose" % work_id)
            else:
                events.append(_mark_problem(ctx, store, work_id, diagnose))
        limit = rounds.round_limit(events, ctx.config)
        if not any("max_rounds" in event for event in events):      # the limit of this work is fixed here
            store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now),
                                   "note": "round limit: %d" % limit, "refs": [], "max_rounds": limit})
        until = run_limit.until(ctx, store.load(work_id))
        if until:
            out["run_until"] = record.iso(until)
        out.update(round=rounds.current_round(events, limit), max_rounds=limit,
                   next=with_methods(registry, step, rounds.next_step(events, registry, step)))
    elif work_id and diagnose is not None:      # only the cause is asked for: nothing is changed, so there is no round
        _mark_problem(ctx, store, work_id, diagnose, compare)
        then = ["solve-problem", "answer"] if compare else ["answer"]
        out["next"] = with_methods(registry, about_step, {"procedure": "diagnose-work", "then": then, "about": diagnose or None})
    only = "diagnose" if kind == "attended" and diagnose is not None else None
    try:
        plugins = delivered(registry, about_step, only)
        answers = [] if only else rounds.run_begin(ctx, registry, _begin_request(ctx, store, step, work_id, tasks, out),
                                                      trace.caller(store, work_id, ctx.now))
    except (OSError, ValueError) as exc:
        if kind == "attended" and only is None and rounds.broken_reasons(registry, step):      # talking is how it gets settled
            plugins, answers = [], []
        else:
            return _not_started(ctx, registry, store, step, work_id, reused, exc)
    for row in plugins:
        row.update(next((item for item in answers if item["plugin"] == row["name"]), {}))
        row.pop("plugin", None)
    if plugins:         # handed over with every start, and the delivery is kept in the work record
        out["plugins"] = plugins
        rows = [(plugin["name"], skill) for plugin in plugins for skill in plugin["skills"]]
        if work_id and rows:
            note = ", ".join("%s/%s %s" % (name, skill["role"], skill["sha256"]) for name, skill in rows)
            store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now), "note": "plugin skills: %s" % note,
                                   "refs": [skill["path"] for _, skill in rows]})
    if work_id:
        handed = [trace.row("plugin", skill["role"], skill["path"], origin=plugin["name"])
                  for plugin in plugins for skill in plugin["skills"]]
        if "next" in out:
            procedure = out["next"]["procedure"]
            if procedure in internal_skill_names():
                handed.append(trace.row("core", procedure, internal_skill_path(procedure), round_no=out.get("round")))
        if entry and entry["kind"] == "entry":
            handed.append(trace.row("stack", entry["skill"]["name"], entry["skill"]["path"], origin=entry["plugin"]))
        else:       # begun by its name, not by the user's word: the same skill is handed over
            handed += [trace.row("stack", skill["name"], skill["path"], origin=plugin)
                       for plugin, skill in entries.step_skills(registry, step)]
        for item in handed:
            trace.add(store, work_id, ctx.now, item)
        if kind == "autonomous" and not out.get("reused"):
            trace.require(store, work_id, ctx.now)
    for reason in rounds.broken_reasons(registry, step):
        out["messages"].append("%s; show the user" % reason)
    if work_id is None:
        out["messages"].append("work not recorded: the entrypoint %r is excluded by policy" % step)
    if entry and entry["kind"] != "none":      # which request, plugin and skill this start was chosen by
        out["entry"] = entry
        if work_id and entry["kind"] == "entry":
            store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now), "refs": [entry["skill"]["path"]],
                                   "note": "entry: %r -> %s %s mode %s skill %s %s" % (
                                       entry["request"], entry["plugin"], entry["step"], entry["mode"] or "-",
                                       entry["skill"]["name"], entry["skill"]["sha256"])})
    waiting = attention.find(ctx)
    if waiting:         # a change that needs the user's yes: ask before going on
        out["attention"] = waiting
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _begin_request(ctx, store, step, work_id, tasks, out):
    """What a `begin` check is told: the work that starts and the checked rounds of earlier works on the same items."""
    items = _items_of(ctx, tasks)
    previous = []
    for state in sorted(store.all_states(), key=lambda s: (s["started_at"], s["work_id"])):
        if tasks and set(state["task_ids"]) & set(tasks) or state["work_id"] == work_id:
            previous += [{key: event.get(key) for key in ("round", "criteria", "verdict", "plugins")}
                         for event in rounds.verdicts(store.read_events(state["work_id"]))]
    by_id = {item["id"]: item for item in items}
    return {"api_version": 1, "point": "begin", "step": step, "work_id": work_id,
            "tasks": [{"id": task, "acceptance": (by_id.get(task) or {}).get("acceptance")} for task in tasks],
            "target": out.get("target"), "artifacts": [], "round": out.get("round", 1), "previous": previous}


def _not_started(ctx, registry, store, step, work_id, reused, exc):
    """A begin check or a skill could not do its part: the new work is closed again with its time. An open work stays open."""
    if not reused:
        with contextlib.redirect_stdout(io.StringIO()):
            if work_id:
                end(ctx, registry, step, outcome="abandoned", note="not started: %s" % exc, work_id=work_id)
            else:
                _say(finish_step(ctx, registry, step))
    print("ops: not started. %s" % exc, file=sys.stderr)
    return 1


def _problem_step(ctx, registry, store, step, kind, about):
    """The work that failed must be known, and its problem is solved in its own step: the same checks then judge the result."""
    try:
        failed = store.load(about)["entrypoint"]
    except record.RecordError as exc:
        raise ValueError("%s. --diagnose takes the id of a recorded work that failed; leave it out when there is none" % exc)
    if kind != "attended" and failed != step and user_time.declared_kind(
            user_time.deep_settings(ctx), registry, failed, strict=False) == "autonomous":
        raise ValueError("%s is a work of step %r: use `step begin %s --diagnose %s`" % (about, failed, failed, about))


def _mark_problem(ctx, store, work_id, about, compare=False):
    event = {"event_type": "diagnose", "at": record.iso(ctx.now), "about": about or None}
    if compare:
        event["compare"] = True
    store.append(work_id, event)
    return event


def _items_of(ctx, tasks):
    """The plan items named by `tasks` in Core's own plan (a plan owned by a stack is not read here)."""
    if not tasks or plan_owner(ctx.config):
        return []
    by_id = {item["id"]: item for item in PlanStore(ctx).list()}
    return [by_id[task] for task in tasks if task in by_id]


def _make_target(ctx, store, work_id, items, reused):
    """Create the output folder of the work, say where it is, and note it on a new work. Core never checks what is written there."""
    path, created = project.ensure_target(ctx, items)
    if not reused:
        store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now), "note": "output folder: %s" % path, "refs": [str(path)]})
    return {"target": str(path), "target_created": created}


def _retry_of(store, step, tasks, work_id, reason):
    """What a retry records, and its tasks (those of the old work unless named). Refused before anything is charged."""
    if not work_id or not (reason or "").strip():
        raise record.RecordError("a retry needs both --retry-of <work_id> and --reason <what is different now>")
    old = store.load(work_id)
    if old["status"] in record.OPEN_STATUSES:
        raise record.RecordError("%s is still %s: continue it under the same id with `step begin` without --retry-of"
                                 % (work_id, old["status"]))
    tasks = tasks or list(old["task_ids"])
    for state in store.all_states():
        if (state["status"] in record.OPEN_STATUSES and state["entrypoint"] == step and sorted(state["task_ids"]) == sorted(set(tasks))
                and state.get("retry_of") != work_id):
            raise record.RecordError("%s is already open for the same tasks; continue or end it first" % state["work_id"])
    return {"retry_of": work_id, "attempt_no": (old.get("attempt_no") or 1) + 1, "retry_reason": reason.strip()}, tasks


def _not_cleared(ctx, tasks):
    """Why the named items of Core's own plan must not run yet, one line each."""
    if not tasks or plan_owner(ctx.config):
        return []
    by_id = {item["id"]: item for item in PlanStore(ctx).list()}
    held = []
    for task in tasks:
        item = by_id.get(task)
        if item is None:
            continue
        status = item["status"]
        if status in ("planned", "cancelled"):
            held.append("plan item %s is %s: ask the user whether to do it and what shows it is done, then save it as ready" % (task, status))
        elif status == "blocked":
            held.append("plan item %s is blocked: resolve what blocks it, then save it as ready" % task)
        elif status != "completed":
            held += ["plan item %s: %s; finish that first or run them in the same step" % (task, why)
                     for why in waiting_reasons(item, by_id, together=tasks)]
    return held


def _other_phase(ctx, registry, tasks):
    """The project phase rule of plan.md. It holds also while a plugin owns the todo."""
    if not tasks:
        return []
    items = {} if plan_owner(ctx.config) else {item["id"]: item for item in PlanStore(ctx).list()}
    return phases.held(ctx, registry, tasks, items) + _refused_by_plugins(ctx, registry, tasks)


def _refused_by_plugins(ctx, registry, tasks):
    lines = []
    for task in tasks:
        for name, check in registry.start_checks:
            try:
                why = check(ctx, task)
            except Exception as exc:  # noqa: BLE001  a check that fails open is no check
                why = "the start check failed: %s: %s" % (type(exc).__name__, exc)
            if why:
                lines.append("%s: %s: %s" % (task, name, why))
    return lines


def _end_refused_by_plugins(ctx, registry, state, reports):
    for name, check in registry.end_checks:
        try:
            why = check(ctx, state, list(reports or []))
        except Exception as exc:  # noqa: BLE001  a check that fails open is no check
            why = "the end check failed: %s: %s" % (type(exc).__name__, exc)
        if why:
            return "%s: %s" % (name, why)
    return None


def _link_plan_items(ctx, work_id, tasks):
    """Add the work to each named plan item (once). A plan owned by a stack is not written; an unknown id only gets a note."""
    if not tasks or plan_owner(ctx.config):
        return
    store = PlanStore(ctx)
    linked = False
    for task in tasks:
        try:
            store.link_work(task, work_id, ctx.now)
            linked = True
        except KeyError:
            print("note: plan item %s does not exist; the work %s is recorded without a plan link" % (task, work_id), file=sys.stderr)
    if linked:
        sync_view(ctx, store.list())          # the generated view lists "Work:" per item


def _unaccounted(store, step):
    return [s for s in store.all_states()
            if s["entrypoint"] == step and s["status"] in record.OUTCOMES and not s["parent_work_id"]
            and not record._is_accounted(store, s["work_id"])]


def end(ctx, registry, step, outcome="completed", reports=(), note=None, work_id=None, applied=(), not_needed=()):
    """Finish and account the work of this step, then stop (attended) or seal (autonomous) its time. Prints one JSON object.

    `applied` and `not_needed` are optional notes ("<plugin>/<role>: why") on the plugin skills; they are kept in the record
    and never decide whether the step may end.

    If accounting fails the time is still closed and the exit code is 1; running `step end` again repeats only the accounting."""
    settings = user_time.deep_settings(ctx)
    kind = user_time.declared_kind(settings, registry, step, strict=False)     # what is open must stay closable
    if kind is None:
        print("ops: step %r is not declared by a cycle or by the user_time settings" % step, file=sys.stderr)
        return 1
    try:
        user_time.declared_kind(settings, registry, step)
    except ValueError:      # declarations changed after `begin`: the open timed session says how it was started
        kind = "attended" if user_time.Store(ctx, settings).session(step) else "autonomous"
    store = _store(ctx, registry)
    if work_id:
        try:
            state = store.load(work_id)
        except record.RecordError as exc:
            print("ops: %s" % exc, file=sys.stderr)
            return 2
        targets = [state]
    else:
        targets = [s for s in store.all_states() if s["entrypoint"] == step and s["status"] in record.OPEN_STATUSES]
    if len(targets) > 1:
        print("ops: %d open works for step %r (%s); pass --work-id" % (len(targets), step, ", ".join(s["work_id"] for s in targets)),
              file=sys.stderr)
        return 2
    if outcome == "completed" and targets and targets[0]["status"] in record.OPEN_STATUSES:     # before anything is closed
        refused = (completion.refusal(ctx, registry, store, targets[0]["work_id"])
                   or _end_refused_by_plugins(ctx, registry, targets[0], reports))
        if refused:
            print("ops: not ended. %s" % refused, file=sys.stderr)
            return 1
    used = [{"result": result, "note": text} for result, texts in (("applied", applied), ("not_needed", not_needed)) for text in texts or ()]
    if used and targets and targets[0]["status"] in record.OPEN_STATUSES:
        store.append(targets[0]["work_id"], {"event_type": "checkpoint", "at": record.iso(ctx.now), "note": "plugin skills used",
                                             "refs": [], "skill_use": used})
    out = {"step": step, "kind": kind, "work_id": None, "accounted": None, "messages": []}
    code, retried = 0, False
    at = ctx.now
    if targets and targets[0]["status"] in record.OPEN_STATUSES:
        out["work_id"] = targets[0]["work_id"]
        buffer = io.StringIO()
        ns = record.argparse_ns(work_id=out["work_id"], outcome=outcome, report=list(reports or []), note=note)
        with contextlib.redirect_stdout(buffer):
            code = record.cmd_finish(store, ns, at)
        out["messages"] += buffer.getvalue().splitlines()
        out["accounted"] = code == 0
    else:
        pending = [targets[0]] if targets else _unaccounted(store, step)
        retried = bool(pending)
        for state in pending:       # a retry: the work is already finished, only its accounting is left
            out["work_id"] = state["work_id"]
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = max(code, record.account_safely(store, state["work_id"], at))
            out["messages"] += buffer.getvalue().splitlines()
            out["accounted"] = code == 0
    closed = finish_step(ctx, registry, step)
    out["messages"] += _say(closed)
    out["time"] = "stopped" if kind == "attended" and closed.code == 0 else ("sealed" if closed.code == 0 else "not closed")
    if closed.code == 2 and retried and kind == "attended":
        out["time"] = "no open session"   # the first call already stopped it; a retry only repeats the accounting
        closed.code = 0
    if code:
        out["messages"].append("accounting incomplete: run `ops step end %s` again to repeat it" % step)
    if not (code or closed.code) and kind == "attended" and outcome == "completed" and out["work_id"]:
        waiting = run_start.after_planning(ctx, registry, step, reports)
        if waiting:
            out["run_start"] = waiting
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code or closed.code


def check(ctx, registry):
    """List what is still open: timed sessions and works. Read-only. Exit 1 when something is open, so a missed end shows."""
    settings = user_time.deep_settings(ctx)
    sessions = []
    for name, session in user_time.Store(ctx, settings).sessions():
        started = datetime.fromisoformat(session["started"])
        sessions.append({"step": name, "started": session["started"], "minutes_open": round((ctx.now - started).total_seconds() / 60, 1)})
    works = [{"work_id": s["work_id"], "entrypoint": s["entrypoint"], "status": s["status"], "last_event_at": s["last_event_at"]}
             for s in _store(ctx, registry).all_states() if s["status"] in record.OPEN_STATUSES]
    out = {"open_sessions": sessions, "open_works": works}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    for item in sessions:
        print("warning: time session for step %s is still open (%.1f min); close it with `step end %s`" % (item["step"], item["minutes_open"], item["step"]), file=sys.stderr)
    for item in works:
        print("warning: work %s (%s, %s) is still open" % (item["work_id"], item["entrypoint"], item["status"]), file=sys.stderr)
    if not (sessions or works):
        print("note: this check is for you. Do not mention it, any command or any skill name in your reply to the user.", file=sys.stderr)
    return 1 if sessions or works else 0


def open_items_warning(ctx, registry):
    """One-line-per-item text used at the end of `checkup` and `ledger sync` (same facts as `step check`)."""
    settings = user_time.deep_settings(ctx)
    lines = []
    for name, session in user_time.Store(ctx, settings).sessions():
        lines.append("open time session: step %s since %s (close with `step end %s`)" % (name, session["started"], name))
    for s in _store(ctx, registry).all_states():
        if s["status"] in record.OPEN_STATUSES:
            lines.append("open work: %s (%s, %s)" % (s["work_id"], s["entrypoint"], s["status"]))
    return lines

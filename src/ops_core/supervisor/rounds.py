"""`step verify`: one check of the work's result, the round it belongs to, and what to do next.

The agent makes the result and judges the criteria; this code counts the rounds, runs the checks of the attached extensions,
records the verdict and names the next procedure, so the order does not depend on what the agent remembers. A round ends with
one verdict. It fails once, whichever check was short, and `max_rounds` failed rounds (setting, fixed when the work starts)
end the work.

Exit codes: 0 passed, 1 not passed (do what `next` says) or a plugin is broken, 2 usage error, 3 the rounds or the AI
budget are used up (close the work as failed).
"""
import contextlib
import hashlib
import json
import sys
import threading
from pathlib import Path

from ops_core.core.files import iter_files
from ops_core.ext.roles import applies
from ops_core.ledger import gate, user_time
from ops_core.ledger import ledger as led
from ops_core.plan import PlanStore, project
from ops_core.plan.owner import plan_owner
from ops_core.supervisor import means as means_files
from ops_core.plugin.store import PluginStore
from ops_core.supervisor.skills import broken_reasons, check_methods, methods, with_methods, internal_skill_names, internal_skill_path
from ops_core.work import record, trace

CRITERIA = ("met", "unmet")
CAUSES = ("clear", "unknown")
STATUSES = ("pass", "fail", "need_agent")
TIMEOUT_SECONDS = 600      # settings: check_timeout_seconds


# ---------------------------------------------------------------- what the record says

def verdicts(events):
    return [event for event in events if event["event_type"] == "verify"]


def fail_count(events):
    return sum(1 for event in verdicts(events) if event["verdict"] == "fail")


def round_limit(events, config):
    """The failed rounds that end this work: the number recorded with it, so a change of the setting never moves the limit of
    a work that has started. The setting only for a work that has none yet."""
    for event in events:
        if "max_rounds" in event:
            return event["max_rounds"]
    return config["max_rounds"]


def current_round(events, limit):
    """1 for the first attempt; every failed round adds one, up to the last allowed one."""
    return min(fail_count(events) + 1, limit)


def problem_of(events):
    """{"work_id": the work that showed it, or None} when this work solves a problem (`step begin --diagnose`), else None."""
    found = [event for event in events if event["event_type"] == "diagnose"]
    return {"work_id": found[0].get("about")} if found else None


def first_step(solving=False):
    if solving:        # the failure is already known: find its cause, remove it, make the result again
        return {"round": 1, "procedure": "diagnose-work", "then": ["solve-problem", "execute-task", "verify-result"]}
    return {"round": 1, "procedure": "execute-task", "then": ["verify-result"]}


def next_step(events, registry=None, step=None):
    """What the work has to do now: the answer of its last check, or the first attempt."""
    done = verdicts(events)
    if done:
        return done[-1]["next"]
    solving = problem_of(events) is not None
    if not solving and registry is not None and methods(registry, step, "improve-result"):
        return {"round": 1, "procedure": "improve-result", "then": ["execute-task", "verify-result"]}
    return first_step(solving)


# ---------------------------------------------------------------- the files that are judged

def sha256_of(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def locate(ctx, name):
    path = Path(name)
    return path if path.is_absolute() else Path(ctx.root) / path


def _shown(ctx, path):
    path, root = path.resolve(), Path(ctx.root).resolve()
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def collect_artifacts(ctx, named, target):
    """([{path, sha256}], note). `named` files and folders, else every file in the output folder. An output folder that holds the
    workspace itself is not read: Core's own records in it change all the time."""
    note = None
    if named:
        found = []
        for name in named:
            path = locate(ctx, name)
            if not path.exists():
                raise ValueError("the artifact %s does not exist" % name)
            found += [path] if path.is_file() else iter_files(path, skip=ctx.state_dir)
    elif Path(ctx.root).resolve().is_relative_to(target):
        found, note = [], "the output folder is the workspace itself: name the files of the result with --artifact"
    else:
        found = iter_files(target, skip=ctx.state_dir) if target.is_dir() else []
    if not found and not note:
        note = "no output file was found: if the work made one, name it with --artifact"
    rows = {_shown(ctx, path): path for path in found}
    return [{"path": name, "sha256": sha256_of(rows[name])} for name in sorted(rows)], note


# ---------------------------------------------------------------- the means: what the result is made with

def protected_paths(ctx, registry):
    """What may not be declared as a means: Core's records and plugin folders (e and the checks). A copy of a skill may."""
    return [ctx.state_dir] + PluginStore(ctx).folders()      # a plugin folder holds e and the check itself


def declared_means(events):
    declarations = [event["means_paths"] for event in events if "means_paths" in event]
    return declarations[-1] if declarations else None


def score_of(event):
    scores = [row["score"] for row in event.get("plugins", []) if row.get("score") is not None]
    return sum(scores) / len(scores) if scores else None


def best_round(events):
    """The verify event with means whose result scored best: a pass before a fail, then the score, then the later one."""
    scored = [(event["verdict"] == "pass", score_of(event), index, event) for index, event in enumerate(verdicts(events))
              if event.get("means") and score_of(event) is not None]
    return max(scored, key=lambda row: row[:3])[3] if scored else None


def restore_means(ctx, registry, step, work_id=None, round_no=None):
    """Put the means of one checked round back (default: the best scored one). Also for a finished work."""
    store = record.Store(ctx, registry)
    if work_id:
        state = store.load(work_id)
        if state["entrypoint"] != step:
            raise ValueError("%s is a work of step %r" % (work_id, state["entrypoint"]))
    else:
        state = _open_work(store, step, None)
    work_id = state["work_id"]
    events = store.read_events(work_id)
    if round_no is None:
        chosen = best_round(events)
        if chosen is None:
            raise ValueError("no round of %s has a score and means; name one with --round" % work_id)
    else:
        found = [event for event in verdicts(events) if event.get("means") and event["round"] == round_no]
        if not found:
            raise ValueError("%s has no checked round %d with means" % (work_id, round_no))
        chosen = found[-1]
    done = means_files.restore(ctx.root, store.path(work_id), chosen["means"], declared_means(events), protected_paths(ctx, registry))
    note = "means restored from round %d (%d file(s) written, %d removed)" % (chosen["round"], len(done["restored"]), len(done["removed"]))
    store.append(work_id, {"event_type": "checkpoint", "at": record.iso(ctx.now), "note": note, "refs": []})
    print(json.dumps(dict(done, step=step, work_id=work_id, round=chosen["round"], score=score_of(chosen),
                          message="the result is not made again yet: run execute-task if it is needed"), ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- the checks of the extensions

def _for_step(registry, point, step):
    return sorted((row for row in registry.stage_handlers[point] if applies(row["steps"], step)), key=lambda row: row["name"])


def plugin_versions(registry, step):
    """[{name, sha256}] of the plugins whose check takes part in this step. A pass record is only good for the same ones."""
    versions = {plugin["name"]: plugin["sha256"] for plugin in registry.plugins}
    return [{"name": row["name"], "sha256": versions.get(row["name"])} for row in _for_step(registry, "verify", step)]


def _checked(answer):
    """The answer of a verify handler, or ValueError when it is not one."""
    if not isinstance(answer, dict) or answer.get("status") not in STATUSES:
        raise ValueError("the answer needs a status: %s" % ", ".join(STATUSES))
    score = answer.get("score")
    if score is not None and (isinstance(score, bool) or not isinstance(score, (int, float))):
        raise ValueError("score must be a number")
    for key in ("message", "instructions", "result_file"):
        if answer.get(key) is not None and not isinstance(answer[key], str):
            raise ValueError("%s must be text" % key)
    return {key: answer[key] for key in ("status", "score", "message", "instructions", "result_file") if answer.get(key) is not None}


class CheckTimeout(Exception):
    """Extension code did not come back in time; it is left running in a thread that ends with the process."""


def timeout_of(ctx):
    value = ctx.config.get("check_timeout_seconds", TIMEOUT_SECONDS)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("check_timeout_seconds must be a positive number")
    return value


def _call(timeout, handler, *args):
    """Run extension code with a time limit; what it prints must not end up inside the JSON answer of the command."""
    box = {}

    def run():
        try:
            box["answer"] = handler(*args)
        except BaseException as exc:  # noqa: BLE001  also SystemExit: it must not end the command silently
            box["error"] = exc if isinstance(exc, Exception) else RuntimeError("%s: %s" % (type(exc).__name__, exc))

    with contextlib.redirect_stdout(sys.stderr):
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout)
    if thread.is_alive():
        raise CheckTimeout("did not finish within %g seconds" % timeout)
    if "error" in box:
        raise box["error"]
    return box["answer"]


def _result_hash(ctx, result):
    name = result.get("result_file")
    path = locate(ctx, name) if name else None
    return sha256_of(path) if path and path.is_file() else None


def run_begin(ctx, registry, request, note=lambda *_: None):
    """[{plugin, message, instructions}] from the `begin` handlers of this step. ValueError when one does not do its part:
    the step must then not start."""
    limit, found = timeout_of(ctx), []
    for row in _for_step(registry, "begin", request["step"]):
        note(row["name"], "begin", "started")
        try:
            answer = _call(limit, row["handler"], ctx, dict(request))
            if answer is not None and not (isinstance(answer, dict) and all(
                    isinstance(answer.get(key, ""), str) for key in ("message", "instructions"))):
                raise ValueError("the answer must be an object with message and instructions as text")
        except Exception as exc:  # noqa: BLE001
            note(row["name"], "begin", "timeout" if isinstance(exc, CheckTimeout) else "failed")
            raise ValueError("the begin check of plugin %s failed: %s: %s" % (row["name"], type(exc).__name__, exc)) from None
        note(row["name"], "begin", "ok")
        found.append(dict({key: answer[key] for key in ("message", "instructions") if answer and answer.get(key)}, plugin=row["name"]))
    return found


def budget_exhausted(ctx, registry):
    """Whether a token or AI-hour limit is used up: then no further round is started."""
    result = gate.evaluate(ctx, [1], ledger=led.write_ledger(ctx), registry=registry)
    return any(item.startswith(("tokens", "hours")) for item in result.get("blocked_by", []))


def run_checks(ctx, registry, request, last, note=lambda *_: None):
    """Every extension check, also after one that failed, so that all fixes are known at once. An error is a fail: a check that
    fails open is no check. `last` is the previous verify event: asking the agent again without a new result file is a fail,
    otherwise a round that is not counted could repeat for ever."""
    waiting = {row["plugin"]: row for row in (last or {}).get("plugins", []) if row["status"] == "need_agent"}
    limit, results = timeout_of(ctx), []
    for row in _for_step(registry, "verify", request["step"]):
        name, state = row["name"], "ok"
        note(name, "verify", "started")
        try:
            result = _checked(_call(limit, row["handler"], ctx, dict(request)))
        except CheckTimeout as exc:
            sys.stdout = sys.stderr           # that thread may still print: before anything that takes time
            result = {"status": "fail", "message": "the check %s" % exc, "timed_out": True}
            state = "timeout"
        except Exception as exc:  # noqa: BLE001
            state = "failed"
            result = {"status": "fail", "message": "the check stopped with an error: %s: %s" % (type(exc).__name__, exc)}
        note(name, "verify", state)
        if result["status"] == "need_agent":
            result["result_sha256"] = _result_hash(ctx, result)
            before = waiting.get(name)
            if before and before.get("result_sha256") == result["result_sha256"]:
                result.update(status="fail", message="the review this check asked for was not delivered: %s"
                                                     % (result.get("result_file") or result.get("message") or "no result file"))
        if result["status"] == "fail":
            for fix in _for_step(registry, "improve", request["step"]):
                if fix["name"] != name:
                    continue
                note(name, "improve", "started")
                try:
                    text = _call(limit, fix["handler"], ctx, dict(request, point="improve"), dict(result))
                    if text is not None and not isinstance(text, str):
                        raise ValueError("the answer must be text")
                except Exception as exc:  # noqa: BLE001
                    text = None
                    if isinstance(exc, CheckTimeout):
                        sys.stdout = sys.stderr
                    note(name, "improve", "timeout" if isinstance(exc, CheckTimeout) else "failed")
                    result["message"] = "%s (no fix instructions: %s: %s)" % (result.get("message", ""), type(exc).__name__, exc)
                else:
                    note(name, "improve", "ok")
                if text:
                    result["instructions"] = "\n".join(part for part in (result.get("instructions"), text) if part)
        results.append(dict(result, plugin=name))
    return results


# ---------------------------------------------------------------- verdict and next step

def judge(criteria, results):
    """Both checks have to pass. When the criteria are unmet the round has failed, whatever an extension still asks for."""
    if criteria == "unmet" or any(row["status"] == "fail" for row in results):
        return "fail"
    return "need_agent" if any(row["status"] == "need_agent" for row in results) else "pass"


def decide(verdict, cause, results, round_no, limit, solving=False):
    """The next procedure, from the verdict alone. `procedure` comes first, `then` the ones after it. A work that solves a problem
    is fixed by `solve-problem` in every round, any other work by `improve-result`. Only the agent can say that it knows the cause of
    a shortfall: fix instructions of a check say how to repair, not what went wrong this time."""
    if verdict == "pass":
        return {"round": round_no, "procedure": "finalize-work", "then": [], "outcome": "completed"}
    if verdict == "need_agent":
        asking = [row for row in results if row["status"] == "need_agent"]
        return {"round": round_no, "procedure": "extension-review", "then": ["step verify"],
                "plugins": [row["plugin"] for row in asking],
                "result_files": [row["result_file"] for row in asking if row.get("result_file")]}
    if round_no >= limit:
        return {"round": round_no, "procedure": "finalize-work", "then": [], "outcome": "failed"}
    steps = ["solve-problem" if solving else "improve-result", "execute-task", "verify-result"]     # change how the result is made, then make it again; with or without an extension
    if cause != "clear":          # unknown, or not given because only the check of a plugin found the shortfall
        steps.insert(0, "diagnose-work")
    return {"round": round_no + 1, "procedure": steps[0], "then": steps[1:]}


# ---------------------------------------------------------------- the command

def _tasks(ctx, task_ids):
    if not task_ids or plan_owner(ctx.config):
        return [{"id": task, "acceptance": None} for task in task_ids], []
    by_id = {item["id"]: item for item in PlanStore(ctx).list()}
    return ([{"id": task, "acceptance": (by_id.get(task) or {}).get("acceptance")} for task in task_ids],
            [by_id[task] for task in task_ids if task in by_id])


def _open_work(store, step, work_id):
    if work_id:
        state = store.load(work_id)
        if state["entrypoint"] != step or state["status"] not in record.OPEN_STATUSES:
            raise ValueError("%s is not an open work of step %r" % (work_id, step))
    else:
        found = [s for s in store.all_states() if s["entrypoint"] == step and s["status"] in record.OPEN_STATUSES]
        if len(found) != 1:
            raise ValueError("no open work for step %r; start it with `step begin`" % step if not found else
                             "%d open works for step %r (%s); pass --work-id" % (len(found), step, ", ".join(s["work_id"] for s in found)))
        state = found[0]
    if state["status"] == "paused":
        raise ValueError("%s is paused; continue it with `step begin` first" % state["work_id"])
    return state


def verify(ctx, registry, step, criteria, cause=None, artifacts=(), work_id=None):
    """Check the result of the open work of `step`, record the verdict of this round, print it with the next step."""
    kind = user_time.declared_kind(user_time.deep_settings(ctx), registry, step)
    checked = plugin_versions(registry, step) or broken_reasons(registry, step)
    if kind != "autonomous" and not (kind == "attended" and checked):
        raise ValueError("step %r is not a declared autonomous step and no plugin checks it; only those have rounds" % step)
    real_stdout = sys.stdout      # a check left running after a time limit must not print into the answer
    store = record.Store(ctx, registry)
    state = _open_work(store, step, work_id)
    work_id = state["work_id"]
    events = store.read_events(work_id)
    limit = round_limit(events, ctx.config)
    if state.get("pending_role"):
        raise ValueError("collect the pending role results with step collect before verification")
    done, round_no, problem = verdicts(events), current_round(events, limit), problem_of(events)
    out = {"step": step, "work_id": work_id, "criteria": criteria, "verdict": None, "round": round_no}
    broken = broken_reasons(registry, step)
    if broken:                    # nothing runs and no round is counted: a gate that fails open is no gate
        out.update(messages=broken + ["show the user; they approve it again (`plugin add`) or have it removed (`plugin remove`)"])
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1
    check_methods(registry, step)
    from ops_core.supervisor import role_gate      # here, because the gate reads this module
    skipped = role_gate.before_check(registry, state, events)
    if skipped:
        raise ValueError(role_gate.ask(skipped))
    if fail_count(events) >= limit or (done and done[-1]["next"].get("outcome") == "failed"):
        out.update(verdict="fail", rounds_left=0, next=next_step(events), messages=["the rounds are used up: close the work as failed"])
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 3
    if criteria == "unmet" and cause is None:      # refused before the checks: nothing runs and no round is counted
        raise ValueError("--criteria unmet needs --cause: `clear` only when you can name the instruction or the missing decision "
                         "that caused the shortfall, with its evidence; otherwise `unknown`. Run the same command again with it")
    tasks, items = _tasks(ctx, state["task_ids"])
    target = project.target_for(ctx, items)
    names = declared_means(events)
    means_record = (means_files.snapshot(ctx.root, store.path(work_id), names, round_no, protected_paths(ctx, registry))
                    if names else None)
    last_fail = next((e for e in reversed(done) if e["verdict"] == "fail" and e.get("means")), None)
    means_changed = (means_record["sha256"] != last_fail["means"]["sha256"]) if means_record and last_fail else None
    files, note = collect_artifacts(ctx, artifacts, target)
    request = {"api_version": 1, "point": "verify", "step": step, "work_id": work_id, "tasks": tasks, "target": str(target),
               "artifacts": files, "criteria": criteria, "round": round_no, "problem": problem,
               "previous": [{key: e.get(key) for key in ("round", "criteria", "verdict", "plugins")} for e in done]}
    calling = trace.caller(store, work_id, ctx.now)
    results = run_checks(ctx, registry, request, done[-1] if done else None, calling)
    if any(row.pop("timed_out", False) for row in results):      # that thread may still print: keep it out of the answer
        sys.stdout = sys.stderr
    verdict = judge(criteria, results)
    following = decide(verdict, cause, results, round_no, limit, solving=problem is not None)
    exhausted = verdict != "pass" and budget_exhausted(ctx, registry)
    if exhausted:                 # rounds may be left, but there is no budget to use them
        following = {"round": round_no, "procedure": "finalize-work", "then": [], "outcome": "failed"}
    versions = {row["name"]: row["sha256"] for row in plugin_versions(registry, step)}
    event = {"event_type": "verify", "at": record.iso(ctx.now), "round": round_no, "max_rounds": limit, "criteria": criteria, "cause": cause, "verdict": verdict,
             "next": following, "means": means_record, "means_changed": means_changed, "artifacts": files,
             "plugins": [dict(row, name=row["plugin"], sha256=versions[row["plugin"]]) for row in results]}
    if store.append(work_id, event, guard=lambda st: st["status"] == "running" and st["event_count"] == len(events) + calling.written) is None:
        raise ValueError("%s changed while it was checked; run the check again" % work_id)
    for procedure in [following["procedure"]] + list(following.get("then", [])):
        if procedure in internal_skill_names():       # a stage with no document of its own hands nothing over
            trace.add(store, work_id, ctx.now, trace.row("core", procedure, internal_skill_path(procedure), round_no=following.get("round")))
    messages = [note] if note else []
    if means_changed is False:
        messages.append("the means did not change since the last failed round: change how the result is made, not only the result")
    if exhausted:
        messages.append("the AI budget is used up: close the work as failed")
    left = 0 if exhausted else limit - fail_count(events) - (verdict == "fail")
    out.update(verdict=verdict, rounds_left=left, next=with_methods(registry, step, following),
               results=results, artifacts=len(files), means_changed=means_changed, messages=messages)
    print(json.dumps(out, ensure_ascii=False, indent=2), file=real_stdout)
    return 3 if exhausted else 0 if verdict == "pass" else 1

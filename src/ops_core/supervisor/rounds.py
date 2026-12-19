"""`step verify`: one check of the work's result, the round it belongs to, and what to do next.

The agent makes the result and judges the criteria; this code counts the rounds, runs the checks of the attached extensions,
records the verdict and names the next procedure, so the order does not depend on what the agent remembers. A round ends with
one verdict. It fails once, whichever check was short, and `MAX_FAILS` failed rounds end the work.

Exit codes: 0 passed, 1 not passed (do what `next` says), 2 usage error, 3 the rounds are used up (close the work as failed).
"""
import contextlib
import hashlib
import json
import sys
from pathlib import Path

from ops_core.core.files import iter_files
from ops_core.ledger import user_time
from ops_core.plan import PlanStore, project
from ops_core.plan.owner import plan_owner
from ops_core.supervisor.skills import check_methods, with_methods
from ops_core.work import record

MAX_FAILS = 3
CRITERIA = ("met", "unmet")
CAUSES = ("clear", "unknown")
STATUSES = ("pass", "fail", "need_agent")


# ---------------------------------------------------------------- what the record says

def verdicts(events):
    return [event for event in events if event["event_type"] == "verify"]


def fail_count(events):
    return sum(1 for event in verdicts(events) if event["verdict"] == "fail")


def current_round(events):
    """1 for the first attempt; every failed round adds one, up to the last allowed one."""
    return min(fail_count(events) + 1, MAX_FAILS)


def problem_of(events):
    """{"work_id": the work that showed it, or None} when this work solves a problem (`step begin --diagnose`), else None."""
    found = [event for event in events if event["event_type"] == "diagnose"]
    return {"work_id": found[0].get("about")} if found else None


def first_step(solving=False):
    if solving:        # the failure is already known: find its cause, remove it, make the result again
        return {"round": 1, "procedure": "diagnose-work", "then": ["solve-problem", "execute-task", "verify-result"]}
    return {"round": 1, "procedure": "execute-task", "then": ["verify-result"]}


def next_step(events):
    """What the work has to do now: the answer of its last check, or the first attempt."""
    done = verdicts(events)
    return done[-1]["next"] if done else first_step(problem_of(events) is not None)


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


# ---------------------------------------------------------------- the checks of the extensions

def extension_versions(registry):
    """[{name, sha256}] of the extensions whose check takes part now. A pass record is only good for the same ones."""
    stacks = {stack["name"]: stack for stack in registry.stacks}
    names = sorted({row["name"] for row in registry.stage_handlers["verify"]})
    return [{"name": name, "sha256": (stacks.get(name) or {}).get("approved_code_sha256")} for name in names]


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


def _call(handler, *args):
    """Run extension code; what it prints must not end up inside the JSON answer of the command."""
    with contextlib.redirect_stdout(sys.stderr):
        return handler(*args)


def _result_hash(ctx, result):
    name = result.get("result_file")
    path = locate(ctx, name) if name else None
    return sha256_of(path) if path and path.is_file() else None


def run_checks(ctx, registry, request, last):
    """Every extension check, also after one that failed, so that all fixes are known at once. An error is a fail: a check that
    fails open is no check. `last` is the previous verify event: asking the agent again without a new result file is a fail,
    otherwise a round that is not counted could repeat for ever."""
    waiting = {row["name"]: row for row in (last or {}).get("extensions", []) if row["status"] == "need_agent"}
    results = []
    for row in sorted(registry.stage_handlers["verify"], key=lambda item: item["name"]):
        name = row["name"]
        try:
            result = _checked(_call(row["handler"], ctx, dict(request)))
        except Exception as exc:  # noqa: BLE001
            result = {"status": "fail", "message": "the check stopped with an error: %s: %s" % (type(exc).__name__, exc)}
        if result["status"] == "need_agent":
            result["result_sha256"] = _result_hash(ctx, result)
            before = waiting.get(name)
            if before and before.get("result_sha256") == result["result_sha256"]:
                result.update(status="fail", message="the review this check asked for was not delivered: %s"
                                                     % (result.get("result_file") or result.get("message") or "no result file"))
        if result["status"] == "fail":
            for fix in registry.stage_handlers["improve"]:
                if fix["name"] != name:
                    continue
                try:
                    text = _call(fix["handler"], ctx, dict(request, point="improve"), dict(result))
                    if text is not None and not isinstance(text, str):
                        raise ValueError("the answer must be text")
                except Exception as exc:  # noqa: BLE001
                    text = None
                    result["message"] = "%s (no fix instructions: %s: %s)" % (result.get("message", ""), type(exc).__name__, exc)
                if text:
                    result["instructions"] = "\n".join(part for part in (result.get("instructions"), text) if part)
        results.append(dict(result, name=name))
    return results


# ---------------------------------------------------------------- verdict and next step

def judge(criteria, results):
    """Both checks have to pass. When the criteria are unmet the round has failed, whatever an extension still asks for."""
    if criteria == "unmet" or any(row["status"] == "fail" for row in results):
        return "fail"
    return "need_agent" if any(row["status"] == "need_agent" for row in results) else "pass"


def decide(verdict, criteria, cause, results, round_no, solving=False):
    """The next procedure, from the verdict alone. `procedure` comes first, `then` the ones after it. A work that solves a problem
    is fixed by `solve-problem` in every round, any other work by `improve-result`."""
    if verdict == "pass":
        return {"round": round_no, "procedure": "finalize-work", "then": [], "outcome": "completed"}
    if verdict == "need_agent":
        asking = [row for row in results if row["status"] == "need_agent"]
        return {"round": round_no, "procedure": "extension-review", "then": ["step verify"],
                "extensions": [row["name"] for row in asking],
                "result_files": [row["result_file"] for row in asking if row.get("result_file")]}
    if round_no >= MAX_FAILS:
        return {"round": round_no, "procedure": "finalize-work", "then": [], "outcome": "failed"}
    steps = ["solve-problem" if solving else "improve-result", "execute-task", "verify-result"]     # change how the result is made, then make it again; with or without an extension
    silent = criteria == "met" and not any(row.get("instructions") for row in results if row["status"] == "fail")
    still_there = solving and criteria == "unmet"              # the problem shows again: the first diagnosis did not hold
    if cause == "unknown" or (cause is None and (silent or still_there)):      # silent: the check that failed names no fix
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
    if user_time.declared_kind(user_time.deep_settings(ctx), registry, step) != "autonomous":
        raise ValueError("step %r is not a declared autonomous step; only those have rounds" % step)
    store = record.Store(ctx, registry)
    state = _open_work(store, step, work_id)
    work_id = state["work_id"]
    events = store.read_events(work_id)
    done, round_no, problem = verdicts(events), current_round(events), problem_of(events)
    check_methods(registry)
    out = {"step": step, "work_id": work_id, "criteria": criteria, "verdict": None, "round": round_no}
    if fail_count(events) >= MAX_FAILS:
        out.update(verdict="fail", rounds_left=0, next=next_step(events), messages=["all %d rounds failed: close the work as failed" % MAX_FAILS])
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 3
    tasks, items = _tasks(ctx, state["task_ids"])
    target = project.target_for(ctx, items)
    files, note = collect_artifacts(ctx, artifacts, target)
    request = {"api_version": 1, "point": "verify", "step": step, "work_id": work_id, "tasks": tasks, "target": str(target),
               "artifacts": files, "criteria": criteria, "round": round_no, "problem": problem,
               "previous": [{key: e.get(key) for key in ("round", "criteria", "verdict", "extensions")} for e in done]}
    results = run_checks(ctx, registry, request, done[-1] if done else None)
    verdict = judge(criteria, results)
    following = decide(verdict, criteria, cause, results, round_no, solving=problem is not None)
    versions = {row["name"]: row["sha256"] for row in extension_versions(registry)}
    event = {"event_type": "verify", "at": record.iso(ctx.now), "round": round_no, "criteria": criteria, "cause": cause, "verdict": verdict,
             "next": following, "artifacts": files, "extensions": [dict(row, sha256=versions[row["name"]]) for row in results]}
    if store.append(work_id, event, guard=lambda st: st["status"] == "running" and st["event_count"] == len(events)) is None:
        raise ValueError("%s changed while it was checked; run the check again" % work_id)
    out.update(verdict=verdict, rounds_left=MAX_FAILS - fail_count(events) - (verdict == "fail"), next=with_methods(registry, following), results=results,
               artifacts=len(files), messages=[note] if note else [])
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if verdict == "pass" else 1

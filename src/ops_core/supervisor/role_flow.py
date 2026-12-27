"""Dispatch a role on an open work. The AI host executes the returned jobs in separate contexts.

Core fixes what both sides are given (input, its digest, the output folder of each) and keeps what came back. It does not
isolate anything itself: for option 2 the host has to give each job its own context.
"""
import json
import hashlib
import difflib
from pathlib import Path
from uuid import uuid4

from ops_core.ext.roles import PROCEDURES
from ops_core.ledger import gate
from ops_core.supervisor import rounds, skills
from ops_core.work import record, trace

SIDES = ("core", "extension")


def _tracked(root, name):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
        raise ValueError("trace file must be an existing file inside the workspace: " + name)
    data = path.read_bytes()
    if len(data) > 1024 * 1024:
        raise ValueError("trace file is larger than 1 MiB")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("trace file must be UTF-8 text")
    return {"path": name, "sha256": hashlib.sha256(data).hexdigest(), "text": text}


def _claims(args, pending):
    claims = []
    for raw in args.applied_instruction:
        try:
            item = json.loads(raw)
        except ValueError:
            raise ValueError("applied-instruction must be a JSON object")
        if not isinstance(item, dict) or set(item) != {"actor", "instruction", "action", "evidence"}:
            raise ValueError("applied-instruction needs actor, instruction, action and evidence")
        if item["actor"] not in pending["actors"] or not all(isinstance(v, str) and v.strip() for v in item.values()):
            raise ValueError("applied-instruction fields must be nonempty text and actor must be assigned")
        claims.append(item)
    return claims


def _save(ctx, store, state, note, **fields):
    event = dict(event_type="checkpoint", at=record.iso(ctx.now), note=note, refs=[], **fields)
    saved = store.append(state["work_id"], event,
                         guard=lambda live: live["status"] == "running" and live.get("pending_role") == state.get("pending_role"))
    if saved is None:
        raise ValueError("work or role changed during dispatch")
    return saved


def _result(pending, **more):
    method = pending.get("method") or {}
    return dict(dispatch_id=pending["dispatch_id"], procedure=pending["procedure"], plugin=method.get("plugin"),
                round=pending.get("round"), **more)


def _input_sha(ctx, text):
    """The digest of the input when it names one file, else None: then the text itself is the fixed input."""
    try:
        path = rounds.locate(ctx, text)
        return rounds.sha256_of(path) if path.is_file() else None
    except OSError:
        return None


def _collect(ctx, store, state, args):
    pending = state.get("pending_role")
    given = {key: getattr(args, key) for key in SIDES + ("comparison",) if getattr(args, key) is not None}
    if not pending or pending["dispatch_id"] != args.dispatch_id:
        for event in store.read_events(args.work_id):
            done = event.get("role_result")
            if done and done["dispatch_id"] == args.dispatch_id and given and given in (
                    done.get("submitted"), {k: done[k] for k in SIDES + ("comparison",) if k in done}):
                return {"dispatch_id": args.dispatch_id, "recorded": True, "already": True}
        raise ValueError("no matching role ready for collection")
    if pending.get("running_code"):
        raise ValueError("no matching role ready for collection: its code did not report back; see `work status`, then `step cancel`")
    expected = set(pending["actors"])
    if len(expected) == 2:
        expected.add("comparison")
    held = pending.get("partial") or {}
    changed = [key for key in given if key in held and held[key] != given[key]]
    if changed:
        raise ValueError("already collected and not replaced: %s" % ", ".join(changed))
    result = dict(held, **given)
    if not set(result) <= expected or not all(text.strip() for text in result.values()):
        raise ValueError("provide nonempty evidence for exactly: " + ", ".join(sorted(expected)))
    if pending.get("input_sha256") and _input_sha(ctx, pending["input"]) != pending["input_sha256"]:
        raise ValueError("the input changed since the dispatch: cancel it and dispatch the new version")
    if set(result) != expected:
        if not args.partial:
            raise ValueError("provide nonempty evidence for exactly: %s (keep one side with --partial)" % ", ".join(sorted(expected)))
        if "comparison" in result:
            raise ValueError("a comparison needs both sides")
        _save(ctx, store, state, "role result kept", role_dispatch=dict(pending, partial=result))
        return {"dispatch_id": args.dispatch_id, "recorded": False, "kept": sorted(result), "waiting": sorted(expected - set(result))}
    claims = _claims(args, pending)
    changes = []
    for before in pending.get("tracked_files", []):
        after = _tracked(ctx.root, before["path"])
        changes.append({"path": before["path"], "before_sha256": before["sha256"], "after_sha256": after["sha256"],
                        "diff": "".join(difflib.unified_diff(before["text"].splitlines(True), after["text"].splitlines(True),
                                                              fromfile="before/" + before["path"], tofile="after/" + before["path"]))})
    _save(ctx, store, state, "role results collected",
          role_result=_result(pending, input_sha256=pending.get("input_sha256"), submitted=given,
                              applied_instructions=claims, changes=changes, **result))
    return {"dispatch_id": args.dispatch_id, "recorded": True}


def _cancel(ctx, store, state, args):
    pending = state.get("pending_role")
    if not pending or pending["dispatch_id"] != args.dispatch_id:
        raise ValueError("no such pending role")
    if not args.reason.strip():
        raise ValueError("--reason says why it is cancelled")
    _save(ctx, store, state, "role cancelled: %s" % args.reason,
          role_result=_result(pending, cancelled=args.reason, code_started=bool(pending.get("running_code") or "code_result" in pending),
                              **(pending.get("partial") or {})))
    return {"dispatch_id": args.dispatch_id, "cancelled": True}


def _code_ran(events, procedure, plugin):
    """Whether this plugin's code was already started for this procedure on this work and may have had an outside effect."""
    for event in events:
        done, ticket = event.get("role_result"), event.get("role_dispatch")
        for row, used in ((done, done and (done.get("code_started") or done.get("error"))),
                          (ticket, ticket and ticket.get("running_code"))):
            if used and row.get("procedure") == procedure and (row.get("plugin") or (row.get("method") or {}).get("plugin")) == plugin:
                return True
    return False


def _paths(ctx, dispatch_id, actors):
    base = Path(ctx.root) / ".ops-roles" / dispatch_id
    found = {}
    for actor in actors:
        (base / actor).mkdir(parents=True, exist_ok=True)
        found[actor] = str(base / actor)
    return found


def run(ctx, registry, args):
    store = record.Store(ctx, registry)
    state = store.load(args.work_id)
    if state["status"] != "running":
        raise ValueError("a role needs a running work")
    if args.step_cmd == "collect":
        return _collect(ctx, store, state, args)
    if args.step_cmd == "cancel":
        return _cancel(ctx, store, state, args)
    if state.get("pending_role"):
        raise ValueError("collect the pending role first: " + state["pending_role"]["dispatch_id"])
    if args.procedure not in PROCEDURES or args.procedure == "extension-review":
        raise ValueError("nothing was dispatched: %r is not a procedure. Name the procedure, not the role or the skill: %s"
                         % (args.procedure, ", ".join(p for p in PROCEDURES if p != "extension-review")))
    if not args.input.strip():
        raise ValueError("nothing was dispatched: --input is empty")
    over = gate.spent(ctx, registry)
    if over:
        raise ValueError("nothing was dispatched: %s. Tell the user and hold the work" % "; ".join(over))
    step = state["entrypoint"]
    if args.procedure == "diagnose-work" and step == "talk" and state.get("diagnoses"):
        about = state["diagnoses"]["work_id"]
        step = store.load(about)["entrypoint"] if about else "work"
    skills.check_methods(registry, step)
    rows = skills.methods(registry, step, args.procedure)
    if args.plugin is not None:
        rows = [r for r in rows if r["plugin"] == args.plugin]
        if not rows:
            raise ValueError("plugin does not provide this procedure")
    if len(rows) > 1:
        raise ValueError("dispatch each applicable method separately with --plugin")
    method = rows[0] if rows else None
    if method:
        if args.option not in (1, 2) or not (args.reason or "").strip():
            raise ValueError("extension must select --option 1 or 2 and give --reason")
    elif args.option is not None or args.reason is not None or args.use_code:
        raise ValueError("Core alone takes no option, reason or plugin code")
    events = store.read_events(args.work_id)
    handler = None
    if args.use_code:
        handler = next((r["handler"] for r in rounds._for_step(registry, "role", step) if r["name"] == method["plugin"]), None)
        if not handler:
            raise ValueError("this plugin has no approved role handler")
        if _code_ran(events, args.procedure, method["plugin"]) and not args.repeat_code:
            raise ValueError("this plugin's code was already started for %s on this work: check what it did, ask the user, "
                             "then pass --repeat-code" % args.procedure)
    actors = {None: ["core"], 1: ["extension"], 2: ["core", "extension"]}[args.option]
    procedure_file = "manage-extension" if args.procedure == "improve-extension-skill" else args.procedure
    core_path = skills.core_skill_root() / "internal" / procedure_file / "SKILL.md"
    skill_versions = {"core": {"path": str(core_path), "sha256": hashlib.sha256(core_path.read_bytes()).hexdigest()}}
    if method:
        skill_versions["extension"] = {"path": method["path"],
            "sha256": hashlib.sha256(Path(method["path"]).read_bytes()).hexdigest()}
    tracked_files = [_tracked(ctx.root, name) for name in args.trace_file]
    ticket = dict(skill_versions=skill_versions, tracked_files=tracked_files, dispatch_id=uuid4().hex, procedure=args.procedure, actors=actors, selected_option=args.option,
                  selection_reason=args.reason, input=args.input, input_sha256=_input_sha(ctx, args.input), method=method,
                  round=rounds.fail_count(events) + 1)
    outputs = _paths(ctx, ticket["dispatch_id"], actors)
    jobs = {actor: {"input": args.input, "input_sha256": ticket["input_sha256"], "procedure": args.procedure,
                    "output_dir": outputs[actor]} for actor in actors}
    if method:
        jobs["extension"]["skill"] = method["path"]
    if handler:
        state = _save(ctx, store, state, "role code started", role_dispatch=dict(ticket, running_code=True))
        request = dict(point="role", work_id=args.work_id, step=step, role=method["role"],
                       procedure=args.procedure, input=args.input, dispatch_id=ticket["dispatch_id"])
        note = trace.caller(store, args.work_id, ctx.now)
        note(method["plugin"], "role", "started")      # unwritable record: the code does not run
        try:
            answer = rounds._call(rounds.timeout_of(ctx), handler, ctx, request)
            if not isinstance(answer, dict) or not answer:
                raise ValueError("role code must return a nonempty JSON object")
            ticket["code_result"] = json.loads(json.dumps(answer, allow_nan=False))
            jobs["extension"]["code_result"] = ticket["code_result"]
        except Exception as exc:
            note(method["plugin"], "role", "timeout" if isinstance(exc, rounds.CheckTimeout) else "failed")
            _save(ctx, store, state, "role code failed", role_result=_result(ticket, error=str(exc), code_started=True))
            raise ValueError("role code failed: %s" % exc) from exc
        note(method["plugin"], "role", "ok")
    _save(ctx, store, state, "role dispatched", role_dispatch=ticket)
    return {"dispatch_id": ticket["dispatch_id"], "jobs": jobs, "isolation_required": args.option == 2}

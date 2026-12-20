"""Dispatch a role on an open work. The AI host executes the returned jobs in separate contexts."""
import json
from uuid import uuid4

from ops_core.ext.roles import PROCEDURES
from ops_core.supervisor import rounds, skills
from ops_core.work import record


def _save(ctx, store, state, note, **fields):
    event = dict(event_type="checkpoint", at=record.iso(ctx.now), note=note, refs=[], **fields)
    saved = store.append(state["work_id"], event,
                         guard=lambda live: live["status"] == "running" and live.get("pending_role") == state.get("pending_role"))
    if saved is None:
        raise ValueError("work or role changed during dispatch")
    return saved


def _collect(ctx, store, state, args):
    pending = state.get("pending_role")
    if not pending or pending["dispatch_id"] != args.dispatch_id or pending.get("running_code"):
        raise ValueError("no matching role ready for collection")
    expected = set(pending["actors"])
    if len(expected) == 2:
        expected.add("comparison")
    result = {key: getattr(args, key) for key in ("core", "extension", "comparison") if getattr(args, key) is not None}
    if set(result) != expected or not all(text.strip() for text in result.values()):
        raise ValueError("provide nonempty evidence for exactly: " + ", ".join(sorted(expected)))
    _save(ctx, store, state, "role results collected", role_result=dict(result, dispatch_id=args.dispatch_id))
    return {"dispatch_id": args.dispatch_id, "recorded": True}


def run(ctx, registry, args):
    store = record.Store(ctx, registry)
    state = store.load(args.work_id)
    if state["status"] != "running":
        raise ValueError("a role needs a running work")
    if args.step_cmd == "collect":
        return _collect(ctx, store, state, args)
    if state.get("pending_role"):
        raise ValueError("collect the pending role first: " + state["pending_role"]["dispatch_id"])
    if args.procedure not in PROCEDURES or args.procedure == "extension-review" or not args.input.strip():
        raise ValueError("a paired procedure and nonempty input are required")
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
    actors = {None: ["core"], 1: ["extension"], 2: ["core", "extension"]}[args.option]
    ticket = dict(dispatch_id=uuid4().hex, procedure=args.procedure, actors=actors, selected_option=args.option,
                  selection_reason=args.reason, input=args.input, method=method)
    jobs = {actor: {"input": args.input, "procedure": args.procedure} for actor in actors}
    if method:
        jobs["extension"]["skill"] = method["path"]
    if args.use_code:
        handler = next((r["handler"] for r in rounds._for_step(registry, "role", step)
                        if r["name"] == method["plugin"]), None)
        if not handler:
            raise ValueError("this plugin has no approved role handler")
        state = _save(ctx, store, state, "role code started", role_dispatch=dict(ticket, running_code=True))
        request = dict(point="role", work_id=args.work_id, step=step, role=method["role"],
                       procedure=args.procedure, input=args.input, dispatch_id=ticket["dispatch_id"])
        try:
            answer = rounds._call(rounds.timeout_of(ctx), handler, ctx, request)
            if not isinstance(answer, dict) or not answer:
                raise ValueError("role code must return a nonempty JSON object")
            ticket["code_result"] = json.loads(json.dumps(answer, allow_nan=False))
            jobs["extension"]["code_result"] = ticket["code_result"]
        except Exception as exc:
            _save(ctx, store, state, "role code failed", role_result={"dispatch_id": ticket["dispatch_id"], "error": str(exc)})
            raise ValueError("role code failed: %s" % exc) from exc
    _save(ctx, store, state, "role dispatched", role_dispatch=ticket)
    return {"dispatch_id": ticket["dispatch_id"], "jobs": jobs, "isolation_required": args.option == 2}

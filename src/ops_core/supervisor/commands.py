"""`stack`, `plugin`, `skill`, `step` and `plan` commands: what the talk skill calls. Output is JSON for the agent.

Exit codes: 0 done, 1 refused (an approval does not match, or a conflict the user must settle), 2 usage error.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from ops_core.ext import scaffold
from ops_core.ext.loader import load_extensions
from ops_core.ext.stacks import StackStore, inspect_stack
from ops_core.plugin import draft as plugin_draft
from ops_core.plugin import settings as plugin_settings
from ops_core.plugin.store import PluginStore, Refused, inspect_plugin
from ops_core.plan import PlanStore, phases
from ops_core.plan.order import readiness
from ops_core.plan.views import ViewStore
from ops_core.plan.owner import outside_note, plan_location, PlanConflict, plan_owner, read_plan
from ops_core.supervisor import entries, rounds, run_start, steps
from ops_core.supervisor.service import save_plan_item
from ops_core.work import connections, record, trace
from ops_core.work.record import RecordError
from ops_core.supervisor.skills import internal_skill_names, internal_skill_summary, list_attached_skills, read_internal_skill
from ops_core.supervisor import tool_commands


def add_arguments(top):
    stack = top.add_parser("stack", help="attach skill and code libraries").add_subparsers(dest="stack_cmd", required=True)
    p = stack.add_parser("inspect", help="read-only review summary of a folder")
    p.add_argument("source")
    p.add_argument("--name")
    p = stack.add_parser("attach", help="attach a folder of documents; its code may only add commands and needs its own approval")
    p.add_argument("source")
    p.add_argument("--name")
    p.add_argument("--approve-code", metavar="SHA256", help="the code digest the user reviewed (see inspect)")
    p = stack.add_parser("create", help="write a new document stack of the user's own and attach it")
    p.add_argument("folder", nargs="?", help="folder name; without it the user is asked and after 15 seconds ops-extension is used")
    stack.add_parser("list", help="attached stacks and whether their code runs")
    stack.add_parser("sync", help="read the stacks again; changed code is disabled")
    stack.add_parser("disable", help="turn a stack off without removing it").add_argument("name")
    stack.add_parser("enable", help="turn a stack on again; code still needs its approval").add_argument("name")
    p = stack.add_parser("approve", help="approve changed code")
    p.add_argument("name")
    p.add_argument("--sha", required=True, help="reviewed code digest")
    p = stack.add_parser("detach", help="remove a stack and restore the plan entry it changed")
    p.add_argument("name")
    p.add_argument("--keep-plan", action="store_true", help="leave a plan entry that was edited after attach")

    plugin = top.add_parser("plugin", help="code and skills that Core runs itself").add_subparsers(dest="plugin_cmd", required=True)
    plugin.add_parser("inspect", help="read-only: what it declares, its files and the digest to approve").add_argument("source")
    p = plugin.add_parser("add", help="add (or approve again) a folder the user reviewed")
    p.add_argument("source")
    p.add_argument("--approve", metavar="SHA256", required=True, help="the digest the user reviewed (see inspect)")
    p.add_argument("--approve-plan", action="store_true", help="hand the plan file to the plugin as it declares")
    p.add_argument("--use-setting", action="append", default=[], metavar="KEY", help="the user chose the plugin's value over theirs")
    p.add_argument("--follow-updates", action=argparse.BooleanOptionalAction, default=None,
                   help="also approve (or stop approving) the later versions its remote Git branch publishes")
    p = plugin.add_parser("draft", help="write the files of a new skill-only plugin; registers nothing, overwrites nothing")
    p.add_argument("folder")
    p.add_argument("--role", action="append", required=True, help="a role the request needs; repeat for more")
    p.add_argument("--step", action="append", help="a step it takes part in (default: work)")
    p.add_argument("--name")
    plugin.add_parser("list", help="plugins and whether they are active or broken")
    p = plugin.add_parser("remove", help="remove a plugin; only when the user asks")
    p.add_argument("name")
    p.add_argument("--keep-plan", action="store_true", help="leave a plan entry that was edited after the approval")
    p.add_argument("--remove-settings", action="store_true", help="also remove the values it added that nobody changed; only on a yes")

    skill = top.add_parser("skill", help="skills of the attached stacks").add_subparsers(dest="skill_cmd", required=True)
    skill.add_parser("list")
    p = skill.add_parser("show")
    p.add_argument("name")
    p.add_argument("--work", metavar="WORK_ID", help="the work that uses it: recorded before the skill is named")
    command = skill.add_parser("command", help="commands the user types for chosen attached skills; only when the user asks").add_subparsers(dest="command_cmd", required=True)
    command.add_parser("list")
    command.add_parser("add").add_argument("names", nargs="+")
    command.add_parser("remove").add_argument("names", nargs="*", help="none: every command made this way")
    p = skill.add_parser("internal", help="Core's own procedures: the list, or the text of one (never a tool skill)")
    p.add_argument("name", nargs="?")

    step = top.add_parser("step", help="begin, verify, end and check one step: time rule, work record, rounds and accounting").add_subparsers(dest="step_cmd", required=True)
    p = step.add_parser("role", help="dispatch a Core procedure and its approved role method")
    p.add_argument("work_id")
    p.add_argument("procedure")
    p.add_argument("--plugin", help="required when multiple methods apply")
    p.add_argument("--option", type=int, choices=(1, 2))
    p.add_argument("--reason")
    p.add_argument("--input", required=True, help="shared original input or immutable reference")
    p.add_argument("--trace-file", action="append", default=[], help="workspace file to track before and after the role")
    p.add_argument("--use-code", action="store_true", help="run the selected plugin's optional role handler")
    p.add_argument("--repeat-code", action="store_true", help="run it again after an earlier start; only with the user's yes")
    p = step.add_parser("collect", help="record the evidence of a dispatched role")
    p.add_argument("work_id")
    p.add_argument("dispatch_id")
    p.add_argument("--core")
    p.add_argument("--extension")
    p.add_argument("--comparison")
    p.add_argument("--applied-instruction", action="append", default=[], help="JSON record with actor, instruction, action and evidence")
    p.add_argument("--partial", action="store_true", help="keep the one side that returned; the role stays pending")
    p = step.add_parser("cancel", help="give up a dispatched role; it does not count as done")
    p.add_argument("work_id")
    p.add_argument("dispatch_id")
    p.add_argument("--reason", required=True)
    p = step.add_parser("begin", help="apply the time rule of the step's kind and start (or reuse) its work; prints work_id")
    p.add_argument("step")
    p.add_argument("--task", action="append", help="plan item id (repeat); the work is linked to it")
    p.add_argument("--title")
    p.add_argument("--mode")
    p.add_argument("--request", help="with `talk`: the user's words as said; a word a plugin declares starts its step instead")
    p.add_argument("--retry-of", metavar="WORK_ID", help="the finished work this one tries again (the user chose it); needs --reason")
    p.add_argument("--reason", help="why it is tried again and what is different now")
    p.add_argument("--means", action="append", help="file or folder used to make the result (repeat)")
    p.add_argument("--requested", metavar="WORDS", help="an autonomous step: the user asked for it, in these words")
    p.add_argument("--auto", action="store_true", help="the waiting time of a shown plan passed")
    p.add_argument("--batch", action="store_true", help="a batch of the server runs a shown plan")
    p.add_argument("--compare", action="store_true", help="with `talk --diagnose`: also compare ways to fix it; change nothing")
    p.add_argument("--diagnose", nargs="?", const="", metavar="WORK_ID", help="find the cause first: in `talk` to answer why that work failed, "
                   "in an autonomous step to solve the problem")
    p = step.add_parser("verify", help="check the result of the open work, record this round and print the next step (exit 0: passed)")
    p.add_argument("step")
    p.add_argument("--criteria", choices=rounds.CRITERIA, required=True, help="your own verdict on the acceptance criteria")
    p.add_argument("--cause", choices=rounds.CAUSES, help="is the cause of the shortfall known? required with `--criteria unmet`; "
                   "clear only with the instruction that caused it and evidence")
    p.add_argument("--artifact", action="append", help="a file or folder of the result (repeat); default: the output folder of the work")
    p.add_argument("--work-id", help="needed only when several works of this step are open")
    p = step.add_parser("restore-means", help="put the means of a checked round back (default: the best scored one)")
    p.add_argument("step")
    p.add_argument("--work-id", help="also a finished work; needed when no single work of this step is open")
    p.add_argument("--round", type=int, dest="round_no")
    p = step.add_parser("end", help="finish and account the work, then stop the time (attended) or seal it (autonomous)")
    p.add_argument("step")
    p.add_argument("--applied", action="append", help='optional note "<plugin>/<role>: what was done"')
    p.add_argument("--not-needed", action="append", help='optional note "<plugin>/<role>: why it was not needed"')
    p.add_argument("--outcome", choices=("completed", "failed", "abandoned"), default="completed")
    p.add_argument("--report", action="append")
    p.add_argument("--note")
    p.add_argument("--work-id", help="needed only when several works of this step are open")
    step.add_parser("check", help="list time sessions and works that are still open (read-only; exit 1 when any)")

    proj = top.add_parser("project", help="the project plan (plan.md): status, check, and approved phase changes").add_subparsers(dest="project_cmd", required=True)
    proj.add_parser("show", help="each project: status, current phase, open items")
    proj.add_parser("check", help="can the file be read (exit 1: no, with line numbers)")
    p = proj.add_parser("set", help="change one line; without --approve only shows it")
    p.add_argument("code")
    p.add_argument("--phase", type=int)
    p.add_argument("--status")
    p.add_argument("--approve", metavar="WORDS", help="the user's own words of approval")
    p.add_argument("--seen", metavar="SHA256", help="the sha256 the shown change had")

    run_cmd = top.add_parser("run", help="a plan that was shown and waits to be started").add_subparsers(dest="run_cmd", required=True)
    p = run_cmd.add_parser("offer", help="the plan was shown to the user: it waits now; prints what to ask")
    p.add_argument("--plan", required=True, help="the file of the plan that was shown")
    p.add_argument("--step", default="work")
    p = run_cmd.add_parser("cancel", help="the user does not want it started")
    p.add_argument("--step", default="work")
    run_cmd.add_parser("show")
    traces = top.add_parser("trace", help="which instruction texts a work was given").add_subparsers(dest="trace_cmd", required=True)
    traces.add_parser("connections", help="what was connected, updated and removed, and hook calls outside any work")
    p = traces.add_parser("show")
    p.add_argument("work_id", nargs="?")
    p.add_argument("--task", help="every work of this plan item")

    plan = top.add_parser("plan", help="the plan and who owns its file").add_subparsers(dest="plan_cmd", required=True)
    plan.add_parser("show")
    plan.add_parser("next", help="which items can run now and why the others are held (read-only)")
    views = plan.add_parser("view", help="views of a second reviewer, kept apart from the plan items (any plan owner)").add_subparsers(dest="view_cmd", required=True)
    p = views.add_parser("add", help="append one view; the summary is stored as given")
    p.add_argument("--item", required=True, help="the plan's own id string for the item")
    p.add_argument("--source", required=True, help="who reviewed: the extension or stack name")
    p.add_argument("--skill", required=True, help="the skill that reviewed")
    p.add_argument("--summary", required=True)
    p.add_argument("--differs", action="store_true", help="the view differs from Core's own")
    views.add_parser("list").add_argument("--item")
    p = plan.add_parser("upsert", help="save one plan item (JSON); only while Core owns the plan file")
    p.add_argument("--item", help="JSON object; default: standard input")


def _print(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _brief(stack):
    """The review summary without long file lists."""
    out = {k: v for k, v in stack.items() if k not in ("knowledge", "skills", "plan_previous", "plan_written")}
    out["skills"] = [item["name"] for item in stack["skills"]]
    out["knowledge_files"] = len(stack.get("knowledge", []))
    return out


def _declared_commands(ctx):
    """After stacks or plugins changed: read the attached skills again and bring the declared commands up to date."""
    fresh = load_extensions(ctx.config)
    StackStore(ctx).restore(fresh)
    return tool_commands.sync(ctx, list_attached_skills(fresh))


def _stack(ctx, registry, args):
    store = StackStore(ctx)
    if args.stack_cmd == "inspect":
        summary = _brief(inspect_stack(ctx, args.source, args.name))
        summary["current_plan"] = read_plan(ctx.root)
        _print(summary)
        return 0
    if args.stack_cmd == "attach":
        summary = inspect_stack(ctx, args.source, args.name)
        if args.approve_code and args.approve_code != summary["code_sha256"]:
            print("ops: the approved code digest does not match the current stack; inspect it again", file=sys.stderr)
            return 1
        stack = store.attach(args.source, name=args.name, approve_code=bool(args.approve_code))
        out = _brief(stack)
        out["pending"] = ["code approval"] if stack["code_files"] and not stack["code_enabled"] else []
        out["plan"] = read_plan(ctx.root)
        out["declared_commands"] = _declared_commands(ctx)
        added = {Path(folder).resolve() for folder in PluginStore(ctx).folders()}
        left = [folder for folder in summary["plugins"] if Path(folder).resolve() not in added]
        if left:
            out["plugins_not_added"] = left
            out["next"] = ("Attaching did not add these plugins. For each run `plugin inspect <folder>`, tell the user what it "
                           "adds and ask whether to add it; the connection is not finished before they answered.")
        _print(out)
        return 0
    if args.stack_cmd == "create":
        folder = args.folder or scaffold.ask_name()[0]
        stack, files = scaffold.create(ctx, folder)
        _print({"created": str(Path(ctx.root).resolve() / folder), "files": files, "name": stack["name"], "attached": True,
                "skills": [item["name"] for item in stack["skills"]]})
        return 0
    if args.stack_cmd == "list":
        rows = []
        for stack in store.list():
            reason = store.code_block_reason(stack) if stack["status"] == "ok" and stack.get("code_files") else None
            declaration = store.declaration_path(stack["name"])
            rows.append({"name": stack["name"], "source": stack["source"], "status": stack["status"], "enabled": stack["enabled"],
                         "declaration": str(declaration) if declaration.is_file() else None, "code_sha256": stack.get("code_sha256"),
                         "skills": len(stack["skills"]), "code": None if not stack.get("code_files") else (reason or "enabled"),
                         "plan_owner": plan_owner(ctx.config) == stack["name"]})
        _print({"stacks": rows, "loaded": [list(item) for item in registry.loaded]})
        return 0
    if args.stack_cmd in ("disable", "enable"):
        stack = store.set_enabled(args.name, args.stack_cmd == "enable")
        current = store.get(args.name)
        _print({"name": stack["name"], "enabled": stack["enabled"], "plan_owner": plan_owner(ctx.config) == stack["name"],
                "code": (store.code_block_reason(current) or "enabled") if current.get("code_files") else None})
        return 0
    if args.stack_cmd == "sync":
        _print({"warnings": store.sync()})
        return 0
    if args.stack_cmd == "approve":
        store.approve_code(args.name, args.sha)
        _print({"name": args.name, "code": store.code_block_reason(store.get(args.name)) or "enabled"})
        return 0
    source = next((item["source"] for item in store.list() if item["name"] == args.name), None)
    kept = store.detach(args.name, keep_plan=args.keep_plan)
    removed = []
    if source:
        removed = tool_commands.remove(ctx, below=source if os.path.isabs(source) else ctx.root / source)
    removed += _declared_commands(ctx)["removed"]
    _print({"detached": args.name, "plan": read_plan(ctx.root), "kept_declaration": kept, "removed_commands": removed})
    return 0


def _internal_skill(args):
    if not args.name:
        _print({"internal_skills": [{"name": name, "summary": internal_skill_summary(name)} for name in internal_skill_names()]})
        return 0
    try:
        sys.stdout.write(read_internal_skill(args.name))
    except (KeyError, ValueError) as exc:
        print("ops: %s" % (exc.args[0] if isinstance(exc, KeyError) else exc), file=sys.stderr)
        return 1
    return 0


def _plugin(ctx, args):
    store = PluginStore(ctx)
    if args.plugin_cmd == "inspect":
        summary = inspect_plugin(ctx, args.source)
        _print(dict(summary, current_plan=read_plan(ctx.root), since_approval=store.changes(summary),
                    settings_plan=plugin_settings.plan(ctx.root, plugin_settings.check(summary["settings"]))))
    elif args.plugin_cmd == "draft":
        _print(plugin_draft.draft(ctx, args.folder, args.role, steps=args.step or ["work"], name=args.name))
    elif args.plugin_cmd == "add":
        entry = store.add(args.source, args.approve, approve_plan=args.approve_plan, follow=args.follow_updates, use_settings=args.use_setting)
        _print(dict(entry, plan=read_plan(ctx.root), declared_commands=_declared_commands(ctx)))
    elif args.plugin_cmd == "list":
        _print({"plugins": store.list()})
    else:
        left = store.remove(args.name, keep_plan=args.keep_plan, remove_settings=args.remove_settings)
        _print(dict(left, removed=args.name, plan=read_plan(ctx.root), declared_commands=_declared_commands(ctx)))
    return 0


def _skill(ctx, registry, args):
    if args.skill_cmd == "internal":
        return _internal_skill(args)
    if args.skill_cmd == "command" and args.command_cmd != "add":
        if args.command_cmd == "list":
            _print({"commands": tool_commands.listed(ctx)})
        else:
            names = args.names or [row["name"] for row in tool_commands.listed(ctx)]
            tool_commands.set_removed(ctx, names, True)
            _print({"removed": tool_commands.remove(ctx, args.names or None)})
        return 0
    skills = list_attached_skills(registry)
    if args.skill_cmd == "command":
        installed, conflicts = tool_commands.add(ctx, skills, args.names)
        tool_commands.set_removed(ctx, args.names, False)
        _print({"installed": installed, "kept_user_files": conflicts})
        return 0
    libraries = {item["name"]: item["source"] for item in registry.stacks}
    for item in skills:
        item["stack"] = next((name for name, source in libraries.items()
                              if Path(item["path"]).is_relative_to(Path(source).resolve())), None)
        item["library_root"] = libraries.get(item["stack"])
    if args.skill_cmd == "list":
        _print({"workspace_root": str(ctx.root), "skills": skills})
        return 0
    found = [item for item in skills if item["name"] == args.name]
    if len(found) != 1:
        print("ops: %s skill named %r" % ("no" if not found else "more than one", args.name), file=sys.stderr)
        return 1
    if args.work:
        store = record.Store(ctx, registry)
        store.load(args.work)
        trace.add(store, args.work, ctx.now, trace.row("stack", args.name, found[0]["path"], origin=found[0]["stack"]))
    _print(dict(found[0], workspace_root=str(ctx.root)))
    return 0


def _project(ctx, registry, args):
    items = [] if plan_owner(ctx.config) else PlanStore(ctx).list()
    if args.project_cmd == "set":
        out = phases.change(ctx, registry, args.code, phase=args.phase, status=args.status, approval=args.approve,
                            seen=args.seen, items=items)
        _print(out)
        return 1 if out["refused"] else 0
    out = phases.summary(ctx, items, registry)
    _print(out)
    return 1 if args.project_cmd == "check" and out["errors"] else 0


def _plan_view(ctx, args):
    store = ViewStore(ctx)
    if args.view_cmd == "list":
        _print({"views": store.list(args.item)})
        return 0
    saved = store.add({"item_id": args.item, "source": args.source, "skill": args.skill, "summary": args.summary,
                       "differs_from_core": args.differs}, ctx.now)
    _print({"view": saved})
    return 0


def _say_leftovers(ctx, ids):
    """What to do with the work left by a completed item: go on with what is cleared, ask once at the end about the rest."""
    status = {item["id"]: item["status"] for item in PlanStore(ctx).list()}
    cleared = [i for i in ids if status.get(i) in ("ready", "in_progress")]
    unclear = [i for i in ids if status.get(i) in ("planned", "blocked")]
    if cleared:
        print("note: %s: already approved. Go on without asking, while the limits in force leave room." % ", ".join(cleared),
              file=sys.stderr)
    if unclear:
        print("note: %s: not approved yet. Do not run it and do not stop for it: go on with the approved items first. When none "
              "can go on, end the report of the whole request with one question asking whether to do it too. It is a question "
              "to the user like any other: its own last line, in their language, written the way the host asks you to mark a "
              "question, then wait for the answer. Do not name commands, skills or checks in the report." % ", ".join(unclear),
              file=sys.stderr)


def _plan(ctx, args, registry=None):
    if args.plan_cmd == "view":
        return _plan_view(ctx, args)
    owner = plan_owner(ctx.config)
    if args.plan_cmd == "show":
        if owner:
            shown = {"owner": owner, "source": str(ctx.root / (plan_location(ctx.config) or "")), "core_may_write": False}
            if outside_note(ctx):
                shown["note"] = outside_note(ctx)
            _print(shown)
        else:
            shown = {"owner": "core", "core_may_write": True, "items": PlanStore(ctx).list()}
            # A person edited the generated view: the edit was kept aside. Say so until it has been taken into the plan.
            edited = sorted(str(path) for path in (ctx.state_dir / "plan").glob("todo.edited*.md"))
            if edited:
                shown["edited_views"] = edited
            if outside_note(ctx):
                shown["note"] = outside_note(ctx)
            _print(shown)
        return 0
    if args.plan_cmd == "next":
        if owner:
            _print({"owner": owner, "source": str(ctx.root / (plan_location(ctx.config) or "")), "core_may_write": False,
                    "note": "read that file by the owning stack's rules to choose what runs next"})
        else:
            _print(dict(owner="core", **readiness(PlanStore(ctx).list())))
        return 0
    try:
        item = json.loads(args.item if args.item is not None else sys.stdin.read())
    except ValueError as exc:
        print("ops: the item is not valid JSON: %s" % exc, file=sys.stderr)
        return 2
    saved, view = save_plan_item(ctx, item, registry)
    _print({"item": saved, "view": view})
    if saved["status"] == "ready" and saved.get("acceptance"):
        print("note: if this acceptance is the user's answer, it must be their whole sentence, endings included: compare it "
              "character by character with what they wrote, and save it again if you shortened or changed it.", file=sys.stderr)
    if saved["status"] == "completed" and not saved.get("work_ids"):
        print("note: no work record is linked to %s, so no time was accounted for it. Run an item with `step begin <step> --task "
              "%s` and `step end` so that its work is recorded." % (saved["id"], saved["id"]), file=sys.stderr)
    if saved["status"] == "completed" and saved.get("leftovers"):
        _say_leftovers(ctx, saved["leftovers"])
    return 0


def _step(ctx, registry, args):
    if args.step_cmd in ("role", "collect", "cancel"):
        from ops_core.supervisor import role_flow
        _print(role_flow.run(ctx, registry, args))
        return 0
    if args.step_cmd == "begin":
        step, mode, entry = args.step, args.mode, None
        if args.request is not None:
            if step != "talk":
                print("ops: --request goes with `step begin talk`", file=sys.stderr)
                return 2
            entry = entries.resolve(ctx, registry, args.request)
            if entry["kind"] in ("broken", "missing"):
                print("ops: not started. %s" % (
                    "the word %r belongs to plugin %s, which is broken: %s. Tell the user and ask" % (entry["word"], entry["plugin"], entry["reason"])
                    if entry["kind"] == "broken" else
                    "plugin %s names the skill %r for %r, and it is not attached" % (entry["plugin"], entry["skill"], entry["word"])),
                      file=sys.stderr)
                return 1
            if entry["kind"] == "candidate":        # nothing is started, so that no second step is left open
                word = entry["candidates"][0].rsplit(" (", 1)[0]
                _print({"started": False, "entry": entry, "next": "nothing is open yet. Run one of these, never both: when the other "
                        "words only ask to do it, `step begin talk --request \"%s\"`; otherwise `step begin talk`" % word})
                return 0
            if entry["kind"] == "entry":
                step, mode = entry["step"], entry["mode"] or mode
                entry["skill"]["sha256"] = hashlib.sha256(Path(entry["skill"]["path"]).read_bytes()).hexdigest()
                entry["request"] = args.request
        return steps.begin(ctx, registry, step, tasks=args.task, title=args.title, mode=mode, entry=entry,
                           retry_of=args.retry_of, reason=args.reason, diagnose=args.diagnose, compare=args.compare, requested=args.requested,
                           auto=args.auto, batch=args.batch, means=args.means)
    if args.step_cmd == "end":
        return steps.end(ctx, registry, args.step, outcome=args.outcome, reports=args.report, note=args.note, work_id=args.work_id,
                         applied=args.applied, not_needed=args.not_needed)
    if args.step_cmd == "verify":
        return rounds.verify(ctx, registry, args.step, args.criteria, cause=args.cause, artifacts=args.artifact, work_id=args.work_id)
    if args.step_cmd == "restore-means":
        return rounds.restore_means(ctx, registry, args.step, work_id=args.work_id, round_no=args.round_no)
    return steps.check(ctx, registry)


def run(ctx, registry, args):
    try:
        if args.group == "stack":
            return _stack(ctx, registry, args)
        if args.group == "skill":
            return _skill(ctx, registry, args)
        if args.group == "plugin":
            return _plugin(ctx, args)
        if args.group == "trace" and args.trace_cmd == "connections":
            _print({"connections": connections.rows(ctx)})
            return 0
        if args.group == "trace":
            if bool(args.work_id) == bool(args.task):
                print("ops: name one work id, or --task", file=sys.stderr)
                return 2
            _print({"works": trace.show(record.Store(ctx, registry), args.work_id, args.task)})
            return 0
        if args.group == "run":
            if args.run_cmd == "offer":
                _print(run_start.offer(ctx, args.step, args.plan))
            elif args.run_cmd == "cancel":
                _print(run_start.cancel(ctx, args.step))
            else:
                _print({"plans": run_start.load(ctx)})
            return 0
        if args.group == "project":
            return _project(ctx, registry, args)
        if args.group == "step":
            return _step(ctx, registry, args)
        return _plan(ctx, args, registry)
    except (PlanConflict, Refused) as exc:
        print("ops: %s" % exc, file=sys.stderr)
        return 1
    except (KeyError, ValueError, OSError, RecordError) as exc:
        print("ops: %s" % (exc.args[0] if isinstance(exc, KeyError) else exc), file=sys.stderr)
        return 2

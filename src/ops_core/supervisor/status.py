"""`ops status`: one read-only view of what Core and the attached extensions know.

Nothing here writes a file or collects usage. A section of an extension that fails is named with its error and the rest is still
shown. Collection state is what the last `ledger sync` reported; a source never synced is shown as not collected, which is
different from measured zero usage.
"""
import json
from datetime import datetime, timedelta

from ops_core.ext import attention
from ops_core.ext.stacks import StackStore
from ops_core.core import tz
from ops_core.ledger import ai_time, ledger as led, user_time
from ops_core.plan import PlanStore, project
from ops_core.plan.views import ViewStore
from ops_core.plugin.store import PluginStore
from ops_core.plan import phases
from ops_core.plan.owner import outside_note, plan_location, plan_owner
from ops_core.supervisor.steps import open_items_warning
from ops_core.work import record


def collection_path(ctx):
    return ctx.state_dir / "autonomy" / "last-collection.json"


def save_collection(ctx, report):
    """Called by `ledger sync`: keep what each source reported, so `status` can show it without collecting again."""
    path = collection_path(ctx)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"at": ctx.now.isoformat(), "report": report}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass        # a status aid must never break collection


def _collection(ctx, registry):
    try:
        saved = json.loads(collection_path(ctx).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    reported = {item.get("source"): item for item in saved.get("report", [])}
    sources = []
    for source in registry.usage_sources:
        name = getattr(source, "name", type(source).__name__)
        item = reported.get(name)
        sources.append({"source": name, "collected": False} if item is None else
                       {"source": name, "ok": item["ok"], "error": item.get("error"), "last_success": item.get("last_success"),
                        "recorded": item.get("recorded", 0)})
    return {"last_sync": saved.get("at"), "sources": sources}


def _person_time(ctx):
    settings = user_time.deep_settings(ctx)
    day, week = user_time.usage(user_time.Store(ctx, settings).events(), ctx, ctx.now)
    return {"used_minutes": {"day": round(day, 1), "week": round(week, 1)},
            "limits": {"daily_minutes": settings.get("daily_minutes"), "weekly_minutes": settings.get("weekly_minutes")}}


def _work(ctx, registry, recent=5):
    states = record.Store(ctx, registry).all_states()
    brief = lambda s: {"work_id": s["work_id"], "entrypoint": s["entrypoint"], "status": s["status"], "task_ids": s["task_ids"],
                       "last_event_at": s["last_event_at"]}
    finished = sorted((s for s in states if s["status"] not in record.OPEN_STATUSES), key=lambda s: s.get("finished_at") or s["last_event_at"], reverse=True)
    return {"open": [brief(s) for s in states if s["status"] in record.OPEN_STATUSES], "recent": [brief(s) for s in finished[:recent]]}


def _plan(ctx):
    owner = plan_owner(ctx.config)
    views = len(ViewStore(ctx).list())
    if owner:
        found = {"owner": owner, "source": str(ctx.root / (plan_location(ctx.config) or "")), "views": views}
        return dict(found, note=outside_note(ctx)) if outside_note(ctx) else found
    items = PlanStore(ctx).list()
    by_status = {}
    for item in items:
        by_status[item["status"]] = by_status.get(item["status"], 0) + 1
    edited = sorted(str(p) for p in (ctx.state_dir / "plan").glob("todo.edited*.md"))
    out = {"owner": "core", "items": len(items), "by_status": by_status, "open_questions": sum(len(i.get("open_questions") or []) for i in items), "views": views}
    if edited:
        out["edited_views"] = edited
    if outside_note(ctx):
        out["note"] = outside_note(ctx)
    return out


def _project(ctx):
    """The project code and name and the folder where the output of work is put (it need not exist yet)."""
    found = project.settings(ctx)
    path = project.target_for(ctx)
    return {"code": found["code"], "name": found["name"], "target": str(path), "target_exists": path.is_dir()}


def _short(tokens):
    return "%.1fM" % (tokens / 1e6) if tokens >= 100000 else "%.0fK" % (tokens / 1e3) if tokens >= 1000 else str(tokens)


def _totals(tokens, cwt, limit):
    return "%s tokens, CWT %s%s" % (_short(tokens), _short(cwt), "" if limit is None else " of %s" % _short(limit))


def _usage(ledger, ctx):
    """This week's and today's tokens, the CWT the limits count, and the week by tool and model."""
    by_tool, by_model, total, estimated, empty = {}, {}, 0, 0, 0
    cwt_by_model, cwt, unknown = {}, 0, 0
    for event in ledger.get("events", []):
        tool = event.get("tool")
        tokens = event["tokens"] if event.get("tokens_known", True) else 0
        total += tokens
        weighted = event.get("cwt")
        unknown += tokens if weighted is None else event.get("cwt_unknown_tokens", 0)
        if weighted is not None:
            cwt += weighted
            name = event.get("model") or "unknown"
            cwt_by_model[name] = cwt_by_model.get(name, 0) + weighted
        basis = str(event.get("basis") or "")
        estimated += tokens if basis.startswith("estimated_") else 0
        empty += basis == "estimated_none"
        if tool:
            by_tool[tool] = by_tool.get(tool, 0) + tokens
            model = event.get("model") or "unknown"
            by_model[model] = by_model.get(model, 0) + tokens
    share = round(100 * estimated / total) if total else 0
    cfg = ctx.config.data
    low = tz.day_start(ctx.now, cfg["timezone"], (cfg.get("reset") or {}).get("time", "00:00"), cfg.get("fixed_zones"))
    high = low + timedelta(days=1)
    week = {"tokens": total, "cwt": led.week_cwt(ledger), "cwt_limit": cfg["limits"].get("cwt")}
    day = {"tokens": led.used_between(ledger, low, high)[0], "cwt": led.cwt_between(ledger, low, high),
           "cwt_limit": (cfg.get("daily_limits") or {}).get("cwt")}
    summary = "week %s; today %s" % (_totals(total, week["cwt"], week["cwt_limit"]), _totals(day["tokens"], day["cwt"], day["cwt_limit"]))
    summary += " (about %d%% estimated)" % share if estimated else ""
    summary += " (no weights for %s tokens, counted one for one)" % _short(unknown) if cwt_by_model and unknown else ""
    out = {"tokens": total, "estimated_tokens": estimated, "estimated_percent": share, "summary": summary, "week": week, "day": day,
           "by_tool": by_tool, "by_model": by_model}
    if cwt_by_model:
        out.update(cwt=cwt, cwt_by_model=cwt_by_model, cwt_unknown_tokens=unknown)
    if empty:
        out["turns_with_nothing_to_estimate_from"] = empty
    return out


def build(ctx, registry):
    warnings = []
    ledger = led.transition(led.read_ledger(led.ledger_path(ctx)), ctx.config.data, ctx.now)    # rolled in memory only
    sections = {}
    for section in registry.status_sections:
        name = getattr(section, "name", type(section).__name__)
        try:
            sections[name] = {"lines": [str(line) for line in section.render(ctx)]}
        except Exception as exc:  # noqa: BLE001  one extension section must not hide the rest
            sections[name] = {"error": "%s: %s" % (type(exc).__name__, exc)}
            warnings.append("status section %s failed: %s: %s" % (name, type(exc).__name__, exc))
    ai = ai_time.compute(ctx, registry, ledger)
    return {
        "now": ctx.now.isoformat(),
        "ledger": {"week_start": ledger["week_start"], "next_reset": ledger["next_reset"], "actual": ledger["actual"], "limits": ledger["limits"]},
        "usage": _usage(ledger, ctx),
        "ai_time": {name: {k: ai[name][k] for k in ("start", "a", "b", "parallel", "events", "estimated")} for name in ("week", "day")},
        "person_time": _person_time(ctx),
        "work": _work(ctx, registry),
        "open_items": open_items_warning(ctx, registry),
        "plan": _plan(ctx),
        "project": _project(ctx),
        "phases": phases.summary(ctx, [] if plan_owner(ctx.config) else PlanStore(ctx).list(), registry),
        "stacks": [{"name": s["name"], "status": s["status"], "enabled": s["enabled"], "skills": len(s["skills"])} for s in StackStore(ctx).list()],
        "plugins": [{key: row.get(key) for key in ("name", "status", "reason", "steps", "entries", "commands")} for row in PluginStore(ctx).list()],
        "collection": _collection(ctx, registry),
        "sections": sections,
        "knowledge": list(registry.knowledge_dirs),
        "attention": attention.find(ctx),
        "warnings": warnings,
    }

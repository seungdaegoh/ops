"""Collect usage through the registered UsageSources and record it. A failing source never blocks work (policy D11):
it is reported, and the same event ids are recorded again after recovery without double counting."""
from datetime import timedelta

from ops_core.ledger import ledger as led
from ops_core.work import connections


def sync(ctx, registry, lookback_days=8):
    """Roll the ledger, then record what every UsageSource found. Returns (ledger, report); report = one dict per source."""
    ledger = led.write_ledger(ctx)
    report = []
    since = ctx.now - timedelta(days=lookback_days)
    for source in registry.usage_sources:
        entry = {"source": getattr(source, "name", type(source).__name__), "ok": True, "recorded": 0, "error": None, "last_success": None}
        try:
            result = source.collect(ctx, since, ctx.now)
            entry.update(ok=result.ok, error=result.error,
                         last_success=result.last_success.isoformat() if result.last_success else None)
            for event in result.events:
                before = len(led.all_events(ledger))
                try:
                    ledger = led.write_ledger(ctx, event)
                except ValueError as e:      # same id, other numbers: keep the first record, never lose the other events
                    if "already exists" not in str(e):
                        raise
                    entry["conflicts"] = entry.get("conflicts", 0) + 1
                    continue
                entry["recorded"] += len(led.all_events(ledger)) - before
        except Exception as e:  # noqa: BLE001  one broken collector must not stop the others
            entry.update(ok=False, error="%s: %s" % (type(e).__name__, e))
        report.append(entry)
    _remember(ctx, report)
    registry.emit("ledger.synced", ctx, {"report": report}, note=_hook_note(ctx, report))
    return ledger, report


def _hook_note(ctx, report):
    """A sync runs with almost every command, so a hook call is kept only when it failed or there was new usage."""
    def note(owner, event, state):
        if state in ("failed", "timeout") or (state == "ok" and any(entry.get("recorded") for entry in report)):
            connections.note(ctx, "hook", "plugin", owner, event=event, state=state)
    return note


def _remember(ctx, report):
    """Keep the report so the read-only `status` can show what each source said last time."""
    from ops_core.supervisor.status import save_collection
    save_collection(ctx, report)

"""How long one autonomous work may go on taking new parts: `run_limits.execution_hours` in ops.json (no default).

It counts from the last start or resume of the work. Nothing that runs is cut off: `ledger gate --work` answers no, so that no
further item or AI call starts and the work is finished and reported.
"""
from datetime import datetime, timedelta

from ops_core.work import record


def until(ctx, state):
    """When this work reaches its limit, or None without one."""
    hours = (ctx.config.get("run_limits") or {}).get("execution_hours")
    if hours is None or state["status"] not in record.OPEN_STATUSES:
        return None
    return datetime.fromisoformat(state["segments"][-1]["start"]) + timedelta(hours=hours)


def reached(ctx, state):
    """Why no further part of this work may start, or None."""
    end = until(ctx, state)
    if end is None or ctx.now < end:
        return None
    return "this run reached its time limit (%s h, at %s): start nothing more in it, finish and report" % (
        ctx.config["run_limits"]["execution_hours"], record.iso(end))

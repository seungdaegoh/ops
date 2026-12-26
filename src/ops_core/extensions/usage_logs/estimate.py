"""A token number for a turn whose tool recorded none. Order: the recorded number, the characters of the turn, the
average of the measured turns of the last 30 days (same tool, else every tool), and zero when there is nothing to compare
with. An estimate is never part of a later average."""
import math
from datetime import datetime, timedelta

AVERAGE_DAYS = 30
MEASURED = ("measured_", "reported_")


def is_measured(basis):
    return str(basis or "").startswith(MEASURED)


def tool_of(event):
    if event.get("tool"):
        return event["tool"]
    source = str(event.get("source", ""))
    return "claude_code" if "claude_code" in source else None      # recorded before events carried a tool


def history(events, now):
    """[(tool, tokens)] of the measured turns already in the ledger."""
    since = now - timedelta(days=AVERAGE_DAYS)
    return [(tool_of(e), e["tokens"]) for e in events
            if e["id"].startswith("turn:") and is_measured(e.get("basis")) and e["tokens"] > 0
            and datetime.fromisoformat(e["at"]) >= since]


def tokens_for(turn, measured_basis, samples):
    """(tokens, basis) of one turn; `samples` is [(tool, tokens)] of measured turns."""
    if turn.tokens is not None:
        return turn.tokens, measured_basis
    if turn.wide_chars or turn.narrow_chars:
        return turn.wide_chars + math.ceil(turn.narrow_chars / 4), "estimated_text"
    values = [t for tool, t in samples if tool == turn.tool] or [t for _, t in samples]
    if values:
        return round(sum(values) / len(values)), "estimated_average"
    return 0, "estimated_none"

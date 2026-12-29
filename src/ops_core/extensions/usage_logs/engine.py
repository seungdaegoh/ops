"""The rules every reader's turns go through, and the UsageSource that wraps one reader.

Per turn (one ledger event):
- only a finished turn: the reader says it ended, or nothing was written for 15 minutes; the rest comes next time;
- execution_hours = the turn's length minus the time the person took to answer a question, the part of each silence beyond
  20 minutes, and the time in which a work was running (that time is the work's own). A sub-agent's time counts beside its
  parent's and also during a work;
- the running spans are stored in the event, so the union of AI time stays reproducible after the record is gone;
- an event id already in the ledger is not sent again, and only weeks the ledger tracks are recorded.
"""
from datetime import datetime, timedelta

from ops_core.ext.api import CollectResult
from ops_core.ledger import ledger as ledger_mod
from ops_core.ledger.events import make_event
from ops_core.extensions.usage_logs import estimate
from ops_core.work.record import Store

IDLE_END_MINUTES = 15
SOURCE = "usage_logs"


def running_spans(start, end, cuts):
    """[start, end] without the time covered by `cuts`."""
    out, cursor = [], start
    for cut_start, cut_end in sorted(cuts):
        if cut_end <= cursor or cut_start >= end:
            continue
        if cut_start > cursor:
            out.append((cursor, cut_start))
        cursor = max(cursor, cut_end)
    if cursor < end:
        out.append((cursor, end))
    return [(a, b) for a, b in out if b > a]


def work_segments(ctx):
    """The spans in which a work was actually running (pauses left out)."""
    spans = []
    for state in Store(ctx).all_states():
        unfinished = datetime.fromisoformat(state["last_event_at"]) if state["status"] == "interrupted" else ctx.now
        spans += [(datetime.fromisoformat(s["start"]), datetime.fromisoformat(s["end"]) if s.get("end") else unfinished)
                  for s in state["segments"]]
    return spans


class ReaderSource:
    def __init__(self, reader):
        self.reader, self.name = reader, reader.NAME

    def samples(self, ctx, module):
        """Token counts of recent measured turns, for the Core gate."""
        try:
            turns, _ = self.reader.read(ctx, ctx.now - timedelta(days=estimate.AVERAGE_DAYS))
        except (OSError, ValueError):
            return []
        return [t.tokens for t in turns if t.tokens and t.id.startswith("turn:")][-30:]

    def collect(self, ctx, since, until):
        ledger = ledger_mod.read_ledger(ledger_mod.ledger_path(ctx))
        weeks = [entry["week_start"] for entry in ledger.get("history", [])]
        weeks.append(ledger.get("week_start") or ledger_mod.week_start(ctx.config.data, ctx.now).isoformat())
        tracked = {datetime.fromisoformat(week) for week in weeks}
        since = min(since, *tracked)
        try:
            turns, problems = self.reader.read(ctx, since)
        except (OSError, ValueError) as error:
            return CollectResult(ok=False, covered=(since, until), error="%s: %s" % (self.name, error))
        recorded = ledger_mod.all_events(ledger)
        known = {event["id"] for event in recorded}
        samples = estimate.history(recorded, ctx.now)
        samples += [(t.tool, t.tokens) for t in turns if t.tokens and t.id.startswith("turn:") and t.id not in known]
        works = work_segments(ctx)
        events = []
        for turn in turns:
            if turn.id in known or turn.start < since:
                continue
            if not turn.done and ctx.now - turn.end < timedelta(minutes=IDLE_END_MINUTES):
                continue
            week = ledger_mod.week_start(ctx.config.data, turn.end)
            if week not in tracked:
                continue
            spans = running_spans(turn.start, turn.end, turn.waits + turn.idles)
            if not turn.id.startswith("sub:"):
                spans = [part for span in spans for part in running_spans(span[0], span[1], works)]
            hours = round(sum((b - a).total_seconds() for a, b in spans) / 3600, 5)
            tokens, basis = estimate.tokens_for(turn, self.reader.BASIS, samples)
            if tokens <= 0 and hours <= 0:
                continue
            event = make_event(turn.id, min(turn.end, week + timedelta(days=7, seconds=-1)), tokens=tokens,
                               execution_hours=hours, source="%s.%s:%s" % (SOURCE, turn.tool, turn.session), basis=basis,
                               spans=spans, span_basis="measured")
            event.update(cache_read_tokens=turn.cache_read, tool=turn.tool)
            if turn.model:
                event["model"] = turn.model
            if turn.cwt is not None:     # worked out once, here: a later price change does not rewrite it
                event.update(cwt=round(turn.cwt), cwt_unknown_tokens=turn.cwt_unknown)
            known.add(turn.id)
            events.append(event)
        return CollectResult(events=events, ok=not problems, last_success=None if problems else ctx.now,
                             covered=(since, until), error="; ".join(problems[:3]) or None)

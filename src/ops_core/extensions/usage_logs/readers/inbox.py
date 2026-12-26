"""The common form, for a tool with no reader: <state folder>/usage-inbox/*.jsonl, one finished turn per line.

    {"tool": "my-agent", "id": "run-17", "start": "2026-12-26T10:00:00+09:00", "end": "2026-12-26T10:04:00+09:00",
     "tokens": 1200, "model": "…", "session": "…", "cache_read_tokens": 0, "chars": 4000, "wide_chars": 900}

`tool`, `id` and `end` are required. Without `tokens` the number is estimated from `chars` (all characters) and
`wide_chars` (the Hangul, Han and Kana among them), or from the average. Do not write turns here that Claude Code or Codex
already record: they would be counted twice.
"""
import json

from ops_core.extensions.usage_logs.turn import Turn, parse_ts, recent_files

NAME = "usage_inbox"
BASIS = "measured_inbox"


def _count(row, key):
    value = row.get(key)
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("%s must be a whole number, 0 or more" % key)
    return value


def _turn(row):
    tool, key = str(row["tool"]).strip(), str(row["id"]).strip()
    if not tool or not key:
        raise ValueError("tool and id must not be empty")
    end = parse_ts(row["end"])
    start = parse_ts(row["start"]) if row.get("start") else end
    if start > end:
        raise ValueError("start is after end")
    wide, chars = _count(row, "wide_chars"), _count(row, "chars")
    turn = Turn("turn:inbox:%s:%s" % (tool, key), tool, start, start, session=row.get("session"), model=row.get("model"),
                cache_read=_count(row, "cache_read_tokens"), done=True)
    turn.advance(end)
    if row.get("tokens") is not None:
        turn.tokens = _count(row, "tokens")
    else:
        turn.wide_chars, turn.narrow_chars = wide, max(chars - wide, 0)
    return turn


def read(ctx, since):
    folder = ctx.state_dir / "usage-inbox"
    turns, problems = [], []
    if not folder.is_dir():
        return turns, problems
    for file in recent_files(folder, "*.jsonl", since):
        for number, line in enumerate(file.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
            if not line.strip():
                continue
            try:
                turns.append(_turn(json.loads(line)))
            except (ValueError, KeyError, TypeError) as error:
                problems.append("%s line %d: %s" % (file.name, number, error))
    return turns, problems

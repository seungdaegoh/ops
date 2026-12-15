"""Person minutes of a time window, from the AI turns inside it (standard library only).

A turn runs from the person's prompt to the end of the answer. The empty time between two turns is a gap, and so is the time
from the window start to the first prompt. A gap shorter than `away_minutes` counts in full together with the turn before it.
A gap of `away_minutes` or more means the person left: the turn just before it is not person time and the gap counts 1 minute.
Turns come from the registered ConversationSources; without a conversation log the caller keeps the wall clock.
"""
from datetime import timedelta

DEFAULT_AWAY_MINUTES = 10


def merge(turns, start, end):
    """Clip the turns to the window, drop empty ones and join overlapping ones (sorted, disjoint)."""
    out = []
    for s, e in sorted((max(s, start), min(e, end)) for s, e in turns if e > start and s < end):
        if e <= s:
            continue
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def _gap_minutes(gap, turn_before, away):
    if gap >= away:
        return 1.0
    return (gap + turn_before).total_seconds() / 60


def presence_minutes(turns, start, end, away_minutes=DEFAULT_AWAY_MINUTES):
    """Person minutes in [start, end] for the AI turns `turns`, a list of (start, end) datetimes."""
    if end <= start:
        return 0.0
    away = timedelta(minutes=away_minutes)
    total, previous_end, previous_turn = 0.0, start, timedelta(0)
    for s, e in merge(turns, start, end):
        total += _gap_minutes(s - previous_end, previous_turn, away)
        previous_end, previous_turn = e, e - s
    total += _gap_minutes(end - previous_end, previous_turn, away)
    return round(total, 2)


def uncharged(covered, start, end):
    """The parts of [start, end] that no (start, end) pair in `covered` holds: each moment of a person is counted once."""
    pieces, cursor = [], start
    for s, e in sorted(covered):
        if e <= cursor or s >= end:
            continue
        if s > cursor:
            pieces.append((cursor, s))
        cursor = max(cursor, e)
    if cursor < end:
        pieces.append((cursor, end))
    return pieces


def conversation_block(turns, change_at, away_minutes=DEFAULT_AWAY_MINUTES):
    """Start of the conversation that ended with a change at `change_at`: walk back over the turns and stop at the first
    gap of `away_minutes` or more. None when no turn ends within that time before the change."""
    away = timedelta(minutes=away_minutes)
    block, anchor = None, change_at
    for s, e in sorted((s, e) for s, e in turns if s <= change_at)[::-1]:
        if anchor - min(e, anchor) >= away:
            break
        anchor = block = s
    return block

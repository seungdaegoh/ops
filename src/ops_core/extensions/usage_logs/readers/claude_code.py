"""Claude Code session records: ~/.claude/projects/<root with every non-alphanumeric as "-">/<session>.jsonl
(override: OPS_TRANSCRIPT_DIR).

Every real prompt of the person starts a turn that lasts until the last answer or tool result before the next prompt.
tokens = input + cache creation + output (cache reads apart). A message id is counted once, so a forked or resumed session
that copies old messages adds nothing. Sub-agent records (<session>/subagents/agent-*.jsonl) give one "sub:" turn each.
"""
import json
import os
import re
from pathlib import Path

from ops_core.extensions.usage_logs import cwt
from ops_core.extensions.usage_logs.turn import Turn, parse_ts, recent_files

NAME = "claude_code"
BASIS = "measured_session_transcript"
CONTINUATION_PREFIX = "This session is being continued from a previous conversation"


def folder(ctx, environ=None):
    """(folder, was it named by the user)."""
    environ = os.environ if environ is None else environ
    override = environ.get("OPS_TRANSCRIPT_DIR")
    if override:
        return Path(override), True
    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ctx.root)), False


def _is_prompt(record):
    if record.get("type") != "user" or record.get("isMeta") or record.get("isSidechain"):
        return False
    origin = record.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return False
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip()) and not content.lstrip().startswith(CONTINUATION_PREFIX)
    return isinstance(content, list) and any(b.get("type") == "text" for b in content) and not any(
        b.get("type") == "tool_result" for b in content)


def _records(path, problems):
    """(kind, time, record) of every user and assistant line with a timestamp."""
    lines = found = 0
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if '"user"' not in line and '"assistant"' not in line:
                continue
            lines += 1
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("type") in ("user", "assistant") and record.get("timestamp"):
                found += 1
                yield record["type"], parse_ts(record["timestamp"]), record
    if lines > 1 and not found:
        problems.append("%s: no line has the expected fields" % path.name)


def _blocks(message):
    content = message.get("content")
    return content if isinstance(content, list) else [{"type": "text", "text": content}] if isinstance(content, str) else []


def _add_answer(turn, message, seen, unmeasured):
    usage, mid = message.get("usage"), message.get("id")
    if usage and mid:
        if mid not in seen:
            seen.add(mid)
            turn.tokens = (turn.tokens or 0) + sum(
                int(usage.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
            turn.cache_read += int(usage.get("cache_read_input_tokens") or 0)
            written = int(usage.get("cache_creation_input_tokens") or 0)
            long = min(written, int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0))
            cwt.add(turn, message.get("model"), fresh=int(usage.get("input_tokens") or 0), write=written - long,
                    write_long=long, cache_read=int(usage.get("cache_read_input_tokens") or 0),
                    output=int(usage.get("output_tokens") or 0))
        turn.model = turn.model or message.get("model")
    elif not usage:                      # an answer without a number: its text is what an estimate can use
        unmeasured.add(id(turn))
        for block in _blocks(message):
            turn.count_text(block.get("text") or "")


def _session(path, seen, problems):
    turns, current, asks, used, unmeasured = [], None, {}, {}, set()
    for kind, at, record in _records(path, problems):
        message = record.get("message") or {}
        if kind == "user" and _is_prompt(record):
            base = record.get("promptId") or record.get("uuid")
            used[base] = used.get(base, 0) + 1
            key = base if used[base] == 1 else "%s#%d" % (base, used[base])
            if current:
                current.done = True
            current = Turn("turn:%s" % key, NAME, at, at, session=record.get("sessionId"))
            prompt = "".join(b.get("text") or "" for b in _blocks(message) if b.get("type") == "text")
            turns.append((current, prompt))
            continue
        if current is None:
            continue
        blocks = _blocks(message)
        answered = [b.get("tool_use_id") for b in blocks
                    if kind == "user" and b.get("type") == "tool_result" and b.get("tool_use_id") in asks]
        current.advance(at, bool(answered))
        if kind == "assistant":
            _add_answer(current, message, seen, unmeasured)
            for block in blocks:
                if block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion":
                    asks[block.get("id")] = at
        else:
            for tool_use in answered:
                current.waits.append((asks.pop(tool_use), at))
    out = []
    for turn, prompt in turns:
        if turn.tokens is None:
            if id(turn) not in unmeasured:
                continue                 # no answer of its own (nothing ran, or every message is a copy)
            turn.count_text(prompt)
        else:
            turn.wide_chars = turn.narrow_chars = 0
        out.append(turn)
    return out


def _subagent(path, seen, problems):
    """A forked agent starts with a copy of its parent's messages (already counted), so its span starts at the last user
    record before its first own message."""
    turn, lead = None, None
    for kind, at, record in _records(path, problems):
        message = record.get("message") or {}
        mid = message.get("id")
        own = kind == "assistant" and bool(message.get("usage")) and bool(mid) and mid not in seen
        if turn is None:
            if not own:
                lead = at if kind == "user" else lead
                continue
            turn = Turn("sub:%s" % path.stem[len("agent-"):], NAME, lead or at, lead or at, session=record.get("sessionId"))
        turn.advance(at)
        if own:
            _add_answer(turn, message, seen, set())
    return turn


def read(ctx, since):
    path, named = folder(ctx)
    if not path.is_dir():
        if named:
            raise OSError("record folder not found: %s" % path)
        return [], []
    seen, turns, problems = set(), [], []
    for file in recent_files(path, "*.jsonl", since):
        turns += _session(file, seen, problems)
    for file in recent_files(path, "*/subagents/agent-*.jsonl", since):   # after the sessions: copies stay the parent's
        item = _subagent(file, seen, problems)
        if item:
            turns.append(item)
    return turns, problems

"""Conversation turns from the logs agent CLIs write, so that person time follows presence (ops_core.ledger.presence).

Optional: list "ops_core.extensions.conversation_logs" in `"extensions"`. Without it person time is the wall clock.
Two formats are read, only for the project at the workspace root:
- message log: one JSONL per session under ~/.claude/projects/<root path with non-alphanumerics as '-'>
  (override: OPS_TRANSCRIPT_DIR);
- turn-event log: one JSONL per thread under ~/.codex/sessions, kept when its working folder is inside the root
  (override: OPS_EVENT_LOG_DIR).
Only the start and end time of each turn are used; no text of a conversation is kept or written anywhere.
"""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

API_VERSION = 1

# the first words of the summary an agent writes when a conversation goes on after its context ran out: not a new prompt
CONTINUATION_PREFIX = "This session is being continued from a previous conversation"

# text an app puts into the conversation by itself: not a new prompt
INJECTED_PREFIXES = (CONTINUATION_PREFIX, "<system-reminder>")
# a turn with no record for this long was not running (the app was closed, or nobody was there): it is cut there.
# Longer than any foreground command an agent waits for.
SILENCE = timedelta(minutes=30)


def _at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _records(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("timestamp"):
                yield record


def _is_prompt(record):
    if record.get("type") != "user" or record.get("isMeta") or record.get("isSidechain"):
        return False
    origin = record.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return False
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip()) and not content.lstrip().startswith(INJECTED_PREFIXES)
    return isinstance(content, list) and any(b.get("type") == "text" for b in content) and not any(
        b.get("type") == "tool_result" for b in content)


def message_turns(path):
    """(prompt time, end of the answer) of every prompt that got an answer."""
    found, current = [], None
    for record in _records(path):
        kind = record.get("type")
        if kind not in ("user", "assistant") or record.get("isMeta"):   # an injected message is not part of the answer
            continue
        if _is_prompt(record):
            current = [_at(record["timestamp"]), _at(record["timestamp"]), False]
            found.append(current)
        elif current is not None:
            at = _at(record["timestamp"])
            if at - current[1] >= SILENCE:
                current = [at, at, False]
                found.append(current)
            current[1] = max(current[1], at)
            current[2] = current[2] or kind == "assistant"
    return [(start, end) for start, end, answered in found if answered]


def event_turns(path, root):
    """Turns of one thread of the turn-event log, or None when the thread belongs to another folder."""
    turns, current = [], None
    for record in _records(path):
        kind, payload = record.get("type"), record.get("payload") or {}
        if kind == "session_meta":
            cwd = payload.get("cwd")
            if cwd and not _inside(root, cwd):
                return None
            continue
        ptype = payload.get("type") if kind == "event_msg" else None
        if ptype == "task_started":
            current = [payload.get("turn_id"), _at(record["timestamp"]), _at(record["timestamp"])]
            turns.append(current)
        elif current is not None and payload.get("turn_id") == current[0]:
            at = _at(record["timestamp"])
            if at - current[2] >= SILENCE:
                current = [current[0], at, at]
                turns.append(current)
            current[2] = max(current[2], at)
            if ptype in ("task_complete", "turn_aborted"):
                current = None
    return [(start, end) for _, start, end in turns]


# what an app writes when work left running in the background ends: the quiet before it was a wait, not an absence
FINISHED_NOTICE = ("<task-notification>", "<status>completed")


def _marks(path, work_id):
    """(time, names the work, reports a finished background task) of every record with a time."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                at = _at(json.loads(line)["timestamp"])
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            yield at, work_id in line, all(text in line for text in FINISHED_NOTICE)


def quiet_stretches(marks, start, end):
    """The parts of [start, end] where nothing was recorded for `SILENCE`, unless a background task ended them."""
    notices = [at for at, _, notice in marks if notice]
    times = sorted(at for at, _, _ in marks)
    out = []
    for before, after in zip(times, times[1:]):
        if after - before < SILENCE or any(timedelta(0) <= n - after <= timedelta(minutes=1) for n in notices):
            continue
        low, high = max(before, start), min(after, end)
        if low < high:
            out.append((low, high))
    return out


# A tool call that reads a file: the file tool, or a shell command that prints it.
_PRINTS = re.compile(r"\b(?:cat|sed|head|tail|less|more|nl|awk|type|Get-Content)\b")
_SKILL_PATH = re.compile(r"[^\s\"'`|;<>()=]*SKILL\.md")


def _commands(record):
    """The texts of the reading tool calls of one record, of either log format."""
    content = (record.get("message") or {}).get("content")
    if record.get("type") == "assistant" and isinstance(content, list):
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            given = block.get("input") or {}
            if block.get("name") == "Read":
                yield str(given.get("file_path") or "")
            elif _PRINTS.search(str(given.get("command") or "")):
                yield str(given["command"])
    payload = record.get("payload") or {}
    if record.get("type") == "response_item" and str(payload.get("type", "")).endswith("call"):
        text = " ".join(str(payload.get(key) or "") for key in ("arguments", "input", "action"))
        if _PRINTS.search(text):
            yield text


def _inside(folder, cwd):
    try:
        Path(cwd).resolve().relative_to(Path(folder).resolve())
        return True
    except (ValueError, OSError):
        return False


def _home(ctx):
    """The user's home, or a folder that is not there when the environment names none: then there is no log to read."""
    try:
        return Path.home()
    except (RuntimeError, OSError):
        return Path(ctx.root) / "no-home"


class ConversationLogs:
    name = "conversation-logs"

    @staticmethod
    def _folders(ctx):
        return (Path(os.environ.get("OPS_TRANSCRIPT_DIR") or
                     _home(ctx) / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ctx.root))),
                Path(os.environ.get("OPS_EVENT_LOG_DIR") or _home(ctx) / ".codex" / "sessions"))

    def quiet(self, ctx, work_id, start, end):
        """[(start, end)] inside a work with no record at all: the app was closed, or nothing was being done. The
        conversation that began the work is read; when none names it, all of the project's. Nothing without a log."""
        messages, threads = self._folders(ctx)
        paths = list(messages.glob("*.jsonl")) if messages.is_dir() else []
        if threads.is_dir():
            paths += [p for p in threads.rglob("*.jsonl")
                      if p.stat().st_mtime >= start.timestamp() and event_turns(p, ctx.root) is not None]
        logs = [list(_marks(p, work_id)) for p in paths if p.stat().st_mtime >= start.timestamp()]
        began = [marks for marks in logs if any(
            named and -60 <= (at - start).total_seconds() <= 600 for at, named, _ in marks)]
        return quiet_stretches([mark for marks in (began or logs) for mark in marks], start, end)

    def reads(self, ctx, work_id, start, end):
        """The `SKILL.md` paths that tool calls read between start and end, in the conversations that name the work.
        Only the paths leave the log."""
        messages, threads = self._folders(ctx)
        paths = list(messages.glob("*.jsonl")) if messages.is_dir() else []
        if threads.is_dir():
            paths += [p for p in threads.rglob("*.jsonl")
                      if p.stat().st_mtime >= start.timestamp() and event_turns(p, ctx.root) is not None]
        found = []
        for path in paths:
            if path.stat().st_mtime < start.timestamp() or not any(named for _, named, _ in _marks(path, work_id)):
                continue
            for record in _records(path):
                try:
                    if not start <= _at(record["timestamp"]) <= end:
                        continue
                except (ValueError, TypeError, AttributeError):
                    continue
                for text in _commands(record):
                    found += _SKILL_PATH.findall(text)
        return list(dict.fromkeys(found))

    def turns(self, ctx, low, high):
        """[(start, end)] overlapping [low, high], or None when this project has no conversation log."""
        messages, threads = self._folders(ctx)
        found, has_log = [], messages.is_dir()
        if has_log:
            for path in messages.glob("*.jsonl"):
                if path.stat().st_mtime >= low.timestamp():
                    found += message_turns(path)
        if threads.is_dir():
            for path in threads.rglob("*.jsonl"):
                if path.stat().st_mtime < low.timestamp():
                    continue
                own = event_turns(path, ctx.root)
                if own is not None:
                    has_log = True
                    found += own
        if not has_log:
            return None
        return sorted((s, e) for s, e in found if e > low and s < high)


def register(registry):
    registry.add_conversation_source(ConversationLogs())

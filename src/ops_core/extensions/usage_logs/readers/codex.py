"""Codex thread records: ~/.codex/sessions/**/*.jsonl (override: OPS_EVENT_LOG_DIR). Only threads whose working folder is
inside the workspace count.

A turn runs from its task_started event to task_complete or turn_aborted. tokens = input - cached input + cache writes +
output of each token_usage_record, one per response id (cached input is kept apart; the running totals in token_count are
not used).
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from ops_core.extensions.usage_logs import cwt
from ops_core.extensions.usage_logs.turn import Turn, parse_ts, recent_files

NAME = "codex"
BASIS = "measured_event_log"


def folder(environ=None):
    environ = os.environ if environ is None else environ
    override = environ.get("OPS_EVENT_LOG_DIR")
    return (Path(override), True) if override else (Path.home() / ".codex" / "sessions", False)


def _inside(root, cwd):
    cwd = str(cwd)
    if cwd.startswith("\\\\?\\"):
        cwd = cwd[4:]
    root, cwd = os.path.normcase(os.path.realpath(str(root))), os.path.normcase(os.path.realpath(cwd))
    return cwd == root or cwd.startswith(root.rstrip("\\/") + os.sep)


def _thread(path, root, seen, problems):
    turns, current, session, model = [], None, None, None
    answered = set()
    counted = totals = 0
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if '"timestamp"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            stamp, kind, payload = record.get("timestamp"), record.get("type"), record.get("payload") or {}
            if not stamp:
                continue
            if kind == "session_meta":
                if not payload.get("cwd") or not _inside(root, payload["cwd"]):
                    return []                # another project's thread
                session = payload.get("session_id") or payload.get("id") or session
                continue
            if session is None:
                continue
            at = parse_ts(stamp)
            if kind == "turn_context":
                model = payload.get("model") or model
                continue
            event = payload.get("type") if kind == "event_msg" else None
            if event == "task_started":
                if current:
                    current.done = True
                current = Turn("turn:%s" % (payload.get("turn_id") or stamp), NAME, at, at, session=session, model=model)
                turns.append(current)
                continue
            if event == "token_count":
                totals += 1
            if kind == "token_usage_record":
                counted += 1
            if current is None:
                continue
            if event in ("user_message", "agent_message"):
                current.count_text(str(payload.get("message") or ""))
                if event == "agent_message":
                    answered.add(current.id)
            if payload.get("turn_id") != current.id[len("turn:"):]:
                continue
            current.advance(at)
            current.model = current.model or model
            if event in ("task_complete", "turn_aborted"):
                done_at = payload.get("completed_at")
                if isinstance(done_at, (int, float)):
                    current.end = max(current.end, datetime.fromtimestamp(done_at, timezone.utc))
                current.done, current = True, None
            elif kind == "token_usage_record":
                usage, response = payload.get("usage"), payload.get("response_id")
                if not isinstance(usage, dict) or not response:
                    problems.append("%s: a token record without usage or response id" % path.name)
                    continue
                if response in seen:
                    current.tokens = current.tokens or 0
                    continue
                seen.add(response)
                cached = int(usage.get("cached_input_tokens") or 0)
                current.tokens = (current.tokens or 0) + (int(usage.get("input_tokens") or 0) - cached
                                                          + int(usage.get("cache_write_input_tokens") or 0)
                                                          + int(usage.get("output_tokens") or 0))
                current.cache_read += cached
                cwt.add(current, model or current.model, fresh=int(usage.get("input_tokens") or 0) - cached,
                        write=int(usage.get("cache_write_input_tokens") or 0), cache_read=cached,
                        output=int(usage.get("output_tokens") or 0))
    if totals and not counted:
        problems.append("%s: has token totals but no token_usage_record; this record format is not read" % path.name)
        return []
    out = []
    for turn in turns:
        if turn.tokens == 0:
            continue                         # only copies of answers counted elsewhere
        if turn.tokens is None and turn.id not in answered:
            turn.tokens = 0                  # nothing answered, so nothing to estimate; its time still counts
        if turn.tokens is not None:
            turn.wide_chars = turn.narrow_chars = 0
        out.append(turn)
    return out


def read(ctx, since):
    path, named = folder()
    if not path.is_dir():
        if named:
            raise OSError("record folder not found: %s" % path)
        return [], []
    seen, turns, problems = set(), [], []
    for file in recent_files(path, "**/*.jsonl", since):
        turns += _thread(file, ctx.root, seen, problems)
    return turns, problems

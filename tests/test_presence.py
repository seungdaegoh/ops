"""Person time from conversation turns: a short pause counts with the AI turn before it, a long pause (away) counts one
minute and drops that turn. Without a conversation log the wall clock stays."""
import json
import os
import unittest
from datetime import timedelta
from pathlib import Path

from release_ops.extensions import conversation_logs
from release_ops.ledger import presence
from release_ops.ledger import user_time as ut
from tests.helpers import TZ, TempRoot, at

DAY = "2026-11-30T"


def when(clock):
    return at(DAY + clock + ":00" + TZ)


def spans(*pairs):
    return [(when(a), when(b)) for a, b in pairs]


class PresenceRuleTest(unittest.TestCase):
    """The six worked examples of the rule."""

    def minutes(self, turns, start, end):
        return presence.presence_minutes(spans(*turns), when(start), when(end))

    def test_one_away_gap_drops_the_turn_before_it(self):
        self.assertEqual(self.minutes([("09:00", "09:05"), ("09:07", "09:10"), ("09:35", "09:39")], "09:00", "09:40"), 13)

    def test_short_gaps_count_in_full(self):
        self.assertEqual(self.minutes([("09:00", "09:05"), ("09:09", "09:15"), ("09:20", "09:28")], "09:00", "09:30"), 30)

    def test_away_right_after_the_start(self):
        self.assertEqual(self.minutes([("09:35", "09:40")], "09:00", "10:00"), 2)

    def test_away_at_the_end(self):
        self.assertEqual(self.minutes([("09:00", "09:04")], "09:00", "09:20"), 1)

    def test_no_turn_at_all(self):
        self.assertEqual(self.minutes([], "09:00", "09:45"), 1)

    def test_overlapping_turns_are_one_turn(self):
        self.assertEqual(self.minutes([("09:00", "09:10"), ("09:05", "09:20")], "09:00", "09:21"), 21)

    def test_block_of_a_change_stops_at_an_away_gap(self):
        turns = spans(("09:00", "09:05"), ("09:30", "09:36"), ("09:38", "09:44"))
        self.assertEqual(presence.conversation_block(turns, when("09:45")), when("09:30"))
        self.assertIsNone(presence.conversation_block(turns, when("10:30")))

    def test_uncharged_parts(self):
        got = presence.uncharged(spans(("09:10", "09:20")), when("09:00"), when("09:30"))
        self.assertEqual(got, spans(("09:00", "09:10"), ("09:20", "09:30")))


class FixedTurns:
    name = "fixed"

    def __init__(self, turns):
        self.value = turns

    def turns(self, ctx, low, high):
        if self.value is None:
            return None
        return [(s, e) for s, e in self.value if e > low and s < high]


class Broken:
    name = "broken"

    def turns(self, ctx, low, high):
        raise OSError("unreadable")


class Note:
    name = "note"

    def __init__(self, path):
        self.path = path

    def paths(self, ctx):
        return [self.path]


class SessionTest(TempRoot):
    def setUp(self):
        super().setUp()
        self.settings["user_time"] = {"attended": ["review", "chat"]}
        self.reg = self.registry()

    def run_cmd(self, cmd, step=None, clock="09:00"):
        r = ut.run(self.ctx(DAY + clock + ":00" + TZ), self.reg, cmd, step)
        return r.code, "\n".join(r.out), "\n".join(r.err)

    def events(self):
        return json.loads((self.ctx().state_dir / "user-time" / "ledger.json").read_text(encoding="utf-8"))["events"]

    def sessions(self):
        return [(e["skill"], e["minutes"], e["stale"]) for e in self.events() if e["mode"] is None]

    def source(self, *turns):
        self.reg.add_conversation_source(FixedTurns(spans(*turns)))

    def test_stop_uses_presence_when_there_is_a_log(self):
        self.source(("09:00", "09:05"), ("09:07", "09:10"), ("09:35", "09:39"))
        self.run_cmd("start", "review")
        self.assertEqual(self.run_cmd("stop", "review", "09:40")[1], "recorded 13.0 minutes")
        self.assertEqual(self.events()[-1]["basis"], "conversation turns")

    def test_stop_without_a_log_keeps_the_wall_clock(self):
        self.reg.add_conversation_source(FixedTurns(None))
        self.run_cmd("start", "review")
        self.assertEqual(self.run_cmd("stop", "review", "09:40")[1], "recorded 40.0 minutes")
        self.assertNotIn("basis", self.events()[-1])

    def test_unreadable_log_keeps_the_wall_clock_and_says_so(self):
        self.reg.add_conversation_source(Broken())
        self.run_cmd("start", "review")
        code, out, err = self.run_cmd("stop", "review", "09:40")
        self.assertEqual((code, out), (0, "recorded 40.0 minutes"))
        self.assertIn("conversation log unreadable", err)

    def test_unended_session_counts_up_to_the_last_turn(self):
        self.source(("09:00", "09:05"), ("09:08", "09:20"))
        self.run_cmd("start", "review")
        self.run_cmd("start", "review", "15:00")
        self.assertEqual(self.sessions(), [("review", 20.0, True)])

    def test_unended_session_with_no_turn_is_zero(self):
        self.source(("08:00", "08:30"))
        self.run_cmd("start", "review")
        self.run_cmd("start", "review", "15:00")
        self.assertEqual(self.sessions(), [("review", 0.0, True)])

    def test_unended_session_without_a_log_is_zero(self):
        self.reg.add_conversation_source(FixedTurns(None))
        self.run_cmd("start", "review")
        self.run_cmd("start", "review", "15:00")
        self.assertEqual(self.sessions(), [("review", 0.0, True)])

    def test_time_charged_by_another_session_is_not_charged_again(self):
        self.source(("09:00", "09:09"), ("09:12", "09:19"), ("09:22", "09:29"))
        self.run_cmd("start", "review")
        self.run_cmd("start", "chat", "09:10")
        self.run_cmd("stop", "chat", "09:20")
        self.run_cmd("stop", "review", "09:30")
        self.assertEqual(self.sessions(), [("chat", 10.0, False), ("review", 20.0, False)])

    def change_note(self, clock):
        note = self.root / "note.txt"
        note.write_text("v1")
        self.reg.add_watched_file(Note(note))
        self.run_cmd("start", "review")
        self.run_cmd("stop", "review", "09:01")               # seals v1
        note.write_text("v2")
        stamp = when(clock).timestamp()
        os.utime(note, (stamp, stamp))

    def charged(self):
        return [e["minutes"] for e in self.events() if e["mode"] == "external-change"]

    def test_outside_change_is_charged_by_its_conversation_block(self):
        self.source(("09:30", "09:38"), ("09:40", "09:48"), ("09:50", "09:55"))
        self.change_note("09:55")
        self.run_cmd("start", "review", "11:00")
        self.assertEqual(self.charged(), [25.0])

    def test_outside_change_is_never_below_the_floor(self):
        self.source(("09:30", "09:33"))
        self.change_note("09:33")
        self.run_cmd("start", "review", "11:00")
        self.assertEqual(self.charged(), [10])

    def test_outside_change_without_a_log_is_the_floor(self):
        self.change_note("09:55")
        self.run_cmd("start", "review", "11:00")
        self.assertEqual(self.charged(), [10])


class ConversationLogsTest(TempRoot):
    """The optional plug-in that reads the logs two agent CLIs write."""

    def setUp(self):
        super().setUp()
        self.messages = self.root / "messages"
        self.threads = self.root / "threads"
        os.environ["RELEASE_OPS_TRANSCRIPT_DIR"] = str(self.messages)
        os.environ["RELEASE_OPS_EVENT_LOG_DIR"] = str(self.threads)
        self.addCleanup(os.environ.pop, "RELEASE_OPS_TRANSCRIPT_DIR", None)
        self.addCleanup(os.environ.pop, "RELEASE_OPS_EVENT_LOG_DIR", None)

    def write(self, folder, name, records):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")

    def turns(self):
        source = conversation_logs.ConversationLogs()
        got = source.turns(self.ctx("2026-11-30T12:00:00" + TZ), when("08:00"), when("12:00"))
        return got if got is None else [(s.astimezone(when("08:00").tzinfo).strftime("%H:%M"),
                                         e.astimezone(when("08:00").tzinfo).strftime("%H:%M")) for s, e in got]

    def message(self, kind, clock, **extra):
        record = {"type": kind, "timestamp": (when(clock) - timedelta(0)).isoformat(),
                  "message": {"content": "hello" if kind == "user" else [{"type": "text", "text": "ok"}]}}
        record.update(extra)
        return record

    def test_no_log_at_all(self):
        self.assertIsNone(self.turns())

    def test_message_log_turns_run_from_prompt_to_answer(self):
        self.write(self.messages, "s.jsonl", [
            self.message("user", "09:00"), self.message("assistant", "09:03"),
            {"type": "user", "timestamp": when("09:04").isoformat(),
             "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}},
            self.message("assistant", "09:05"),
            self.message("user", "09:20", isMeta=True),
            self.message("user", "09:30"), self.message("assistant", "09:31"),
            self.message("user", "09:50")])                    # no answer yet: not a turn
        self.assertEqual(self.turns(), [("09:00", "09:05"), ("09:30", "09:31")])

    def event(self, ptype, clock, turn):
        return {"timestamp": when(clock).isoformat(), "type": "event_msg", "payload": {"type": ptype, "turn_id": turn}}

    def test_event_log_turns_count_only_for_this_project(self):
        self.write(self.threads, "mine.jsonl", [
            {"timestamp": when("09:00").isoformat(), "type": "session_meta", "payload": {"cwd": str(self.root)}},
            self.event("task_started", "09:00", "a"), self.event("task_complete", "09:06", "a")])
        self.write(self.threads, "other.jsonl", [
            {"timestamp": when("10:00").isoformat(), "type": "session_meta", "payload": {"cwd": "/somewhere/else"}},
            self.event("task_started", "10:00", "b"), self.event("task_complete", "10:06", "b")])
        self.assertEqual(self.turns(), [("09:00", "09:06")])

    def test_registering_adds_the_source(self):
        reg = self.registry()
        conversation_logs.register(reg)
        self.assertEqual([s.name for s in reg.conversation_sources], ["conversation-logs"])


if __name__ == "__main__":
    unittest.main()

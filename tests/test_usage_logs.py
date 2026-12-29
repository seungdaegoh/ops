"""The built-in usage collection, in one process: fake records of each tool, a temporary workspace."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from ops_core.cli import main

NOW = datetime.now(timezone.utc)


def at(minutes_ago):
    return (NOW - timedelta(minutes=minutes_ago)).isoformat()


def run(root, *args):
    text = io.StringIO()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(io.StringIO()):
        code = main(["--root", str(root), *args])
    assert code == 0, text.getvalue()
    return text.getvalue()


def lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def prompt(key, when, text="go"):
    return {"type": "user", "timestamp": when, "promptId": key, "sessionId": "s", "message": {"content": text}}


def answer(mid, when, usage=None, text="ok"):
    message = {"id": mid, "model": "m1", "content": [{"type": "text", "text": text}]}
    if usage:
        message["usage"] = usage
    return {"type": "assistant", "timestamp": when, "message": message}


class UsageLogsTest(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        base = Path(holder.name).resolve()
        self.root, self.claude, self.codex = base / "project", base / "claude", base / "codex"
        for folder in (self.root, self.claude, self.codex):
            folder.mkdir()
        patch = mock.patch.dict(os.environ, {"OPS_TRANSCRIPT_DIR": str(self.claude), "OPS_EVENT_LOG_DIR": str(self.codex)})
        patch.start()
        self.addCleanup(patch.stop)
        run(self.root, "setup", "--tools", "none")
        # a week that began a few days ago, so that records of the last hour are always inside it
        path = self.root / "ops.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["reset"] = {"day": (NOW - timedelta(days=3)).strftime("%A"), "time": "00:00"}
        path.write_text(json.dumps(config), encoding="utf-8")

    def sync(self):
        run(self.root, "ledger", "sync")
        status = json.loads(run(self.root, "status"))
        return status, {row["source"]: row for row in status["collection"]["sources"]}

    def events(self):
        ledger = next(self.root.rglob("budget-ledger.json"))
        return {e["id"]: e for e in json.loads(ledger.read_text())["events"]}

    def test_cwt_weighs_each_model_and_says_what_it_cannot(self):
        def reply(mid, when, model, usage):
            row = answer(mid, when, usage)
            row["message"]["model"] = model
            return row

        usage = {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 2000,
                 "cache_creation_input_tokens": 400, "cache_creation": {"ephemeral_1h_input_tokens": 100}}
        lines(self.claude / "s.jsonl", [
            prompt("p1", at(90)), reply("a1", at(89), "claude-sonnet-5-6[1m]", usage),
            reply("a2", at(88), "claude-haiku-5-5", {"input_tokens": 1000, "output_tokens": 100}),
            reply("a3", at(87), "m1", {"input_tokens": 500, "output_tokens": 0})])
        status, _ = self.sync()
        event = self.events()["turn:p1"]
        # sonnet: 1000 + 300*1.25 + 100*2 + 2000*0.05 + 200*5 = 2675; haiku: 1000*0.05 + 100*0.25 = 75
        self.assertEqual((event["cwt"], event["cwt_unknown_tokens"], event["tokens"]), (2750, 500, 3200))
        self.assertEqual(status["usage"]["cwt"], 2750)
        self.assertEqual((status["usage"]["week"]["tokens"], status["usage"]["week"]["cwt"]), (3200, 3250))
        self.assertEqual(status["usage"]["summary"].split("; ")[0], "week 3K tokens, CWT 3K of 100.0M")
        self.assertIn("(no weights for 500 tokens, counted one for one)", status["usage"]["summary"])

    def claude_session(self):
        usage = {"input_tokens": 1000, "cache_creation_input_tokens": 0, "output_tokens": 200, "cache_read_input_tokens": 50}
        lines(self.claude / "s.jsonl", [
            prompt("p1", at(90)), answer("a1", at(89), usage), answer("a1", at(88), usage),
            answer("a2", at(48), {"input_tokens": 1, "output_tokens": 1}),                    # 40 minutes of silence
            prompt("p2", at(3)), answer("a3", at(2), usage)])                                  # still in progress

    def codex_thread(self, name="t", cwd=None, record=True):
        rows = [{"timestamp": at(30), "type": "session_meta", "payload": {"cwd": str(cwd or self.root), "session_id": name}},
                {"timestamp": at(29), "type": "event_msg", "payload": {"type": "task_started", "turn_id": name + "-1"}}]
        token = {"timestamp": at(28), "type": "token_usage_record",
                 "payload": {"turn_id": name + "-1", "response_id": "r1", "usage":
                             {"input_tokens": 500, "cached_input_tokens": 100, "cache_write_input_tokens": 0, "output_tokens": 20}}}
        rows += [token, token] if record else [
            {"timestamp": at(28), "type": "event_msg", "payload": {"type": "token_count", "info": {}}}]
        rows.append({"timestamp": at(27), "type": "event_msg", "payload": {"type": "task_complete", "turn_id": name + "-1"}})
        lines(self.codex / "2026" / (name + ".jsonl"), rows)

    def test_recorded_numbers_rules_and_a_second_run(self):
        self.claude_session()
        self.codex_thread()
        self.codex_thread("other", cwd=self.root.parent / "elsewhere")
        status, sources = self.sync()
        events = self.events()
        self.assertEqual(sorted(events), ["turn:p1", "turn:t-1"])
        self.assertEqual((events["turn:p1"]["tokens"], events["turn:p1"]["cache_read_tokens"]), (1202, 50))
        self.assertAlmostEqual(events["turn:p1"]["execution_hours"], 22 / 60, places=3)   # 2 + the capped 20 minutes
        self.assertEqual((events["turn:t-1"]["tokens"], events["turn:t-1"]["cache_read_tokens"]), (420, 100))
        self.assertEqual(status["usage"]["by_tool"], {"claude_code": 1202, "codex": 420})
        _, sources = self.sync()
        self.assertEqual([sources[n]["recorded"] for n in ("claude_code", "codex", "usage_inbox")], [0, 0, 0])

    def test_inbox_estimates_count_and_do_not_feed_the_average(self):
        inbox = next(self.root.rglob("autonomy"), None)
        state = self.root / "ops"
        row = lambda key, **more: dict({"tool": "new-agent", "id": key, "start": at(60), "end": at(59)}, **more)
        lines(state / "usage-inbox" / "a.jsonl", [row("measured", tokens=900), row("text", chars=400, wide_chars=100),
                                                  row("nothing")])
        status, _ = self.sync()
        got = {key.split(":")[-1]: (e["tokens"], e["basis"]) for key, e in self.events().items()}
        self.assertEqual(got, {"measured": (900, "measured_inbox"), "text": (175, "estimated_text"),
                               "nothing": (900, "estimated_average")}, inbox)
        self.assertEqual(status["ledger"]["actual"]["tokens"], 1975)
        self.assertEqual(status["usage"]["estimated_tokens"], 1075)
        for number in (1, 2):
            lines(state / "usage-inbox" / ("b%d.jsonl" % number), [row("more%d" % number)])
            self.sync()
            self.assertEqual(self.events()["turn:inbox:new-agent:more%d" % number]["tokens"], 900)

    def test_nothing_to_compare_with_is_zero_and_shown(self):
        lines(self.root / "ops" / "usage-inbox" / "a.jsonl",
              [{"tool": "new-agent", "id": "1", "start": at(60), "end": at(58)}])
        status, _ = self.sync()
        self.assertEqual(status["usage"]["turns_with_nothing_to_estimate_from"], 1)

    def test_one_broken_reader_does_not_stop_the_others(self):
        self.claude_session()
        self.codex_thread(record=False)
        _, sources = self.sync()
        self.assertFalse(sources["codex"]["ok"])
        self.assertIn("token_usage_record", sources["codex"]["error"])
        self.assertTrue(sources["claude_code"]["ok"])
        self.assertEqual(list(self.events()), ["turn:p1"])

    def test_a_named_folder_that_is_missing_is_an_error(self):
        with mock.patch.dict(os.environ, {"OPS_TRANSCRIPT_DIR": str(self.claude / "gone")}):
            _, sources = self.sync()
        self.assertFalse(sources["claude_code"]["ok"])


if __name__ == "__main__":
    unittest.main()

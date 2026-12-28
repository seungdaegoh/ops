"""A plan that was shown waits: it starts on the user's word, after the set time, or in a batch, and only once."""
import json
import os
import unittest
from datetime import datetime
from unittest import mock

from ops_core.core.context import Context
from ops_core.supervisor import run_start
from tests.test_plugins import PluginCase


class RunStartTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)
        (self.root / "plan-note.md").write_text("do the thing", encoding="utf-8")

    def configure(self, **more):
        path = self.root / "ops.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(more)
        path.write_text(json.dumps(data), encoding="utf-8")

    def at(self, text):
        return Context.create(self.root, now=datetime.fromisoformat(text))

    def test_a_shown_plan_starts_only_on_a_ground(self):
        self.assertEqual(self.ok("run", "offer", "--plan", "plan-note.md")["say"], "Shall I start now?")
        self.assertIn("shown and not answered", self.cli("step", "begin", "work").stderr)
        self.assertIn("does not start by itself", self.cli("step", "begin", "work", "--auto").stderr)
        self.ok("step", "begin", "work", "--requested", "start now")
        self.assertEqual(self.ok("run", "show")["plans"]["work"]["state"], "started")
        self.ok("step", "begin", "work")        # the work that goes on is not asked about again

    def test_a_cancelled_plan_does_not_start_by_itself(self):
        self.configure(run_start={"auto_after_minutes": 1})
        self.ok("run", "offer", "--plan", "plan-note.md")
        self.ok("run", "cancel")
        self.assertIn("no plan", self.cli("step", "begin", "work", "--auto").stderr)

    def test_a_plan_shown_for_two_steps_is_answered_once(self):
        self.configure(run_start={"auto_after_minutes": 1})
        (self.root / "other.md").write_text("another plan", encoding="utf-8")
        for answer in ("started", "canceled"):
            with self.subTest(answer):
                self.ok("run", "offer", "--step", "run-tasks", "--plan", "plan-note.md")
                self.ok("run", "offer", "--step", "review", "--plan", "other.md")
                self.ok("run", "offer", "--plan", "plan-note.md")
                if answer == "started":
                    self.ok("step", "begin", "work", "--requested", "start now")
                else:
                    self.ok("run", "cancel")
                plans = self.ok("run", "show")["plans"]
                self.assertEqual((plans["run-tasks"]["state"], plans["review"]["state"]), (answer, "waiting"))
                later = self.at("2099-01-01T00:00:00+00:00")
                self.assertIn("no plan", run_start.refusal(later, "run-tasks", auto=True))
                self.assertIsNone(run_start.refusal(later, "review", auto=True))      # a different plan still waits

    def test_the_waiting_time_and_a_changed_plan(self):
        self.configure(run_start={"auto_after_minutes": 20}, timezone="Asia/Taipei")
        out = run_start.offer(self.at("2026-12-27T14:15:00+08:00"), "work", "plan-note.md")
        clock = datetime.fromisoformat("2026-12-27T14:35:00+08:00").astimezone().strftime("%H:%M")
        self.assertIn("20 minutes (%s)" % clock, out["say"])
        self.assertIn("too early", run_start.refusal(self.at("2026-12-27T14:20:00+08:00"), "work", auto=True))
        self.assertIsNone(run_start.refusal(self.at("2026-12-27T14:35:00+08:00"), "work", auto=True))
        (self.root / "plan-note.md").write_text("another thing", encoding="utf-8")
        self.assertIn("changed", run_start.refusal(self.at("2026-12-27T14:35:00+08:00"), "work", auto=True))

    def test_the_batch_notice(self):
        file = self.root / "batch.json"
        here = self.root.resolve().as_posix()
        with mock.patch.dict(os.environ, {"OPS_BATCH_CONFIG": str(file)}):
            def say(now):
                return run_start.offer(self.at(now), "work", "plan-note.md")["say"]
            self.assertEqual(say("2026-12-27T09:00:00+08:00"), "Shall I start now?")
            file.write_text(json.dumps({"timezone": "Asia/Taipei", "workspaces": [here]}), encoding="utf-8")
            for now, word in (("09:29", "today at 09:30"), ("09:30", "today at 22:00"), ("21:59", "today at 22:00")):
                self.assertIn(word, say("2026-12-27T%s:00+08:00" % now))
            self.assertIn("tomorrow at 09:30", say("2026-12-27T14:00:00+00:00"))      # 22:00 in the file's zone
            file.write_text(json.dumps({"timezone": "Asia/Taipei", "workspaces": ["/elsewhere/*"]}), encoding="utf-8")
            self.assertEqual(say("2026-12-27T09:00:00+08:00"), "Shall I start now?")
            for bad in ("{", json.dumps({"timezone": "Asia/Taipei"}), json.dumps({"timezone": "No/Where", "workspaces": [here]}),
                        json.dumps({"timezone": "Asia/Taipei", "workspaces": [here], "times": ["25:00"]})):
                file.write_text(bad, encoding="utf-8")
                self.assertIn("batch settings are wrong", say("2026-12-27T09:00:00+08:00"))


if __name__ == "__main__":
    unittest.main()

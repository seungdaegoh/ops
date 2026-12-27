"""One run has a time limit when the workspace or an approved plugin sets one; a plugin can hold a step from ending."""
import json
import unittest
from datetime import datetime, timedelta

from tests.helpers import make_plugin
from tests.test_plugins import PluginCase


class RunLimitTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)

    def configure(self, value):
        path = self.root / "ops.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), run_limits=value)), encoding="utf-8")

    def later(self, work, until, hours):
        now = datetime.fromisoformat(until) + timedelta(hours=hours)
        return self.cli("--now", now.isoformat(), "ledger", "gate", "--sample", "10", "--work", work)

    def test_a_run_takes_nothing_more_after_its_time(self):
        self.configure({"execution_hours": 6})
        begun = self.ok("step", "begin", "work", "--title", "x")
        self.assertIn("run_until", begun)
        early = self.later(begun["work_id"], begun["run_until"], -0.1)
        self.assertEqual(early.returncode, 0, early.stdout + early.stderr)
        refused = self.later(begun["work_id"], begun["run_until"], 0.1)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("run_limits.execution_hours", json.loads(refused.stdout)["blocked_by"])
        self.assertEqual(self.cli("ledger", "gate", "--sample", "10").returncode, 0)      # other work is not held by it

    def test_without_a_setting_there_is_no_limit(self):
        begun = self.ok("step", "begin", "work", "--title", "x")
        self.assertNotIn("run_until", begun)
        self.assertEqual(self.later(begun["work_id"], datetime.now().astimezone().isoformat(), 50).returncode, 0)

    def test_wrong_values_are_refused(self):
        for value in ({"execution_hours": -1}, {"execution_hours": "6"}, {"hours": 6}, 6):
            self.configure(value)
            self.assertEqual(self.cli("status").returncode, 2, value)

    def test_a_plugin_may_bring_the_limit_and_the_users_value_stays(self):
        self.configure({"execution_hours": 2})
        self.add(make_plugin(self.root / "long", "long", steps=("work",), settings={"run_limits": {"execution_hours": 6}}))
        self.assertEqual(json.loads((self.root / "ops.json").read_text(encoding="utf-8"))["run_limits"], {"execution_hours": 2})
        for number, value in enumerate(({"execution_hours": 0}, {"execution_hours": True}, {"other": 1})):
            bad = make_plugin(self.root / ("bad-%d" % number), "bad", steps=("work",), settings={"run_limits": value})
            self.assertNotEqual(self.cli("plugin", "inspect", str(bad)).returncode, 0, value)


class EndCheckTest(PluginCase):
    def test_a_plugin_holds_the_end_but_never_an_abandoned_work(self):
        self.assertEqual(self.cli("setup").returncode, 0)
        self.add(make_plugin(self.root / "hold-kit", "hold-kit", steps=("talk",), module=(
            "def check(ctx, state, reports):\n    if state['entrypoint'] != 'talk':\n        return None\n"
            "    if reports == ['boom']:\n        raise RuntimeError('x')\n    return None if reports else 'no report'\n"
            "def register(registry):\n    registry.add_end_check(check)\n")))
        self.ok("step", "begin", "talk")
        for more, word in (((), "no report"), (("--report", "boom"), "end check failed")):
            held = self.cli("step", "end", "talk", *more)
            self.assertEqual(held.returncode, 1)
            self.assertIn(word, held.stderr)
        self.assertEqual(self.cli("step", "end", "talk", "--report", "r.md").returncode, 0)
        self.ok("step", "begin", "talk")
        self.assertEqual(self.cli("step", "end", "talk", "--outcome", "abandoned").returncode, 0)


if __name__ == "__main__":
    unittest.main()

"""A request to compare is recorded with the solving role; a used-up token limit holds new work and roles."""
import json
import unittest

from tests.test_plugins import PluginCase


class CompareAndBudgetTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)
        (self.root / "finding.md").write_text("cause and ways", encoding="utf-8")

    def role(self, work, procedure):
        ticket = self.ok("step", "role", work, procedure, "--input", "finding.md")["dispatch_id"]
        self.ok("step", "collect", work, ticket, "--core", "compared")

    def test_a_comparison_is_not_closed_without_the_solving_role(self):
        began = self.ok("step", "begin", "talk", "--diagnose", "--compare")
        self.assertEqual(began["next"]["then"], ["solve-problem", "answer"])
        work = began["work_id"]
        self.role(work, "diagnose-work")
        refused = self.cli("step", "end", "talk")
        self.assertIn("solve-problem", refused.stdout + refused.stderr)
        self.role(work, "solve-problem")
        self.assertEqual(self.cli("step", "end", "talk").returncode, 0)

    def test_compare_needs_a_diagnosis_conversation(self):
        self.assertIn("--compare", self.cli("step", "begin", "talk", "--compare").stderr)

    def test_a_used_up_limit_holds_work_and_roles_but_not_the_conversation(self):
        work = self.ok("step", "begin", "talk", "--diagnose", "--compare")["work_id"]
        config = self.root / "ops.json"
        data = json.loads(config.read_text(encoding="utf-8"))
        data["limits"] = {"tokens": 1}
        config.write_text(json.dumps(data), encoding="utf-8")
        self.ok("ledger", "record", "--id", "seed", "--tokens", "100", "--hours", "0", "--source", "test")
        self.assertIn("token limit is used up", self.cli("step", "begin", "work").stderr)
        self.assertIn("token limit is used up", self.cli("step", "role", work, "diagnose-work", "--input", "finding.md").stderr)
        self.assertEqual(self.cli("step", "end", "talk").returncode, 0)


if __name__ == "__main__":
    unittest.main()

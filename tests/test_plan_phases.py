"""plan.md: which phase a project is in, and the two lines a command may change (plan/phases.py)."""
import unittest

from ops_core.plan import phases

PLAN = """# Plan

## Project A — first
- Goal: ship
- Status: active
- Current Phase: **2** (building)
### Phase 1 — design
- Done when: designed
### Phase 2 — build
- Status: cancelled
- Done when: built

```
## Project FENCED — an example, not a project
```

## Project B — second
- Status: stopped
"""


class PlanPhasesTest(unittest.TestCase):
    def setUp(self):
        self.parsed = phases.parse(PLAN)
        self.plan = dict(self.parsed, exists=True, path="plan.md")

    def test_projects_are_read(self):
        a = self.parsed["projects"]["A"]
        self.assertEqual((a["goal"], a["status"], a["phase"], a["phases"][2]["done_when"]), ("ship", "active", 2, "built"))
        self.assertEqual(sorted(self.parsed["projects"]), ["A", "B"])

    def test_only_the_current_phase_may_start(self):
        self.assertIsNone(phases.why_held(self.plan, "A", 2))
        self.assertIn("Phase 2", phases.why_held(self.plan, "A", 1))
        self.assertIn("not in", phases.why_held(self.plan, "C", 1))

    def test_a_project_that_cannot_be_read_holds_only_itself(self):
        self.assertIn("Status is one of", phases.why_held(self.plan, "B", 1))
        self.assertIsNone(phases.why_held(self.plan, "A", 2))

    def test_a_missing_or_unreadable_number_is_not_guessed(self):
        read = phases.parse("## Project A\n- Current Phase: soon\n## Project B\n- Current Phase: 5\n### Phase 1\n")
        self.assertEqual([(e["project"], e["line"]) for e in read["errors"]], [("A", 2), ("B", 4)])
        self.assertIsNone(read["projects"]["A"]["phase"])

    def test_a_project_named_twice_is_reported(self):
        read = phases.parse("## Project A\n## Project A\n- Status: paused\n")
        self.assertIn("twice", read["errors"][0]["problem"])
        self.assertEqual(read["projects"]["A"]["status"], "active")

    def test_no_plan_file_holds_nothing_unless_one_was_named(self):
        self.assertIsNone(phases.why_held({"exists": False, "errors": []}, "A", 1))
        gone = {"exists": False, "errors": [{"problem": "the plan file x is missing"}]}
        self.assertIn("missing", phases.why_held(gone, "A", 1))


if __name__ == "__main__":
    unittest.main()

"""plan.md: only the current phase of an active project starts; commands change one line, and only with the user's words."""
import json
import unittest

from tests.test_plugins import PluginCase

PLAN = """# Plan

## Project RU — Real user
- Goal: a skill that runs
- Status: active
- Current Phase: **1 design** since May
Free text stays.

### Phase 1 — gather
- Done when: approved

### Phase 2 — build
- Done when: reviewed

## Project NO — New ops
- Status: finished

## Project SV — server
- Current Phase: **없음(시작 전)**
"""


class PhasesTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)
        self.plan = self.root / "plan.md"

    def write(self, text=PLAN):
        self.plan.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))

    def item(self, name, phase=None, project="RU"):
        data = {"id": name, "title": name, "status": "ready", "acceptance": "done", "project": project}
        if phase:
            data["phase"] = phase
        self.ok("plan", "upsert", "--item", json.dumps(data))

    def begin(self, task):
        result = self.cli("step", "begin", "work", "--task", task)
        if result.returncode == 0:
            self.ok("step", "end", "work", "--outcome", "abandoned")
        return result

    def test_without_a_plan_nothing_changes_and_setup_makes_none(self):
        self.assertFalse(self.plan.exists())
        self.item("a", 2)
        self.assertEqual(self.begin("a").returncode, 0)

    def test_only_the_current_phase_of_an_active_project_starts(self):
        self.write()
        self.item("one", 1)
        self.item("two", 2)
        self.item("free")
        self.item("other", 1, "NO")
        self.assertEqual(self.begin("one").returncode, 0)
        self.assertEqual(self.begin("free").returncode, 0)
        held = self.begin("two")
        self.assertEqual(held.returncode, 1)
        self.assertIn("Phase 1", held.stderr)
        self.assertIn("Status is one of", self.begin("other").stderr)      # only that project is held
        self.assertEqual(self.cli("project", "check").returncode, 1)
        self.assertEqual([e["project"] for e in self.ok("project", "show")["errors"]], ["NO"])

    def test_a_phase_changes_only_with_approval_and_only_that_line(self):
        self.write()
        self.item("one", 1)
        self.item("two", 2)
        before = self.plan.read_bytes()
        shown = self.ok("project", "set", "RU", "--phase", "2")
        self.assertEqual((shown["applied"], shown["open_items"], self.plan.read_bytes()), (False, ["one"], before))
        stale = self.cli("project", "set", "RU", "--phase", "2", "--approve", "yes", "--seen", "0" * 64)
        self.assertNotEqual(stale.returncode, 0)
        self.assertTrue(self.ok("project", "set", "RU", "--phase", "2", "--approve", "yes, go on", "--seen", shown["sha256"])["applied"])
        self.assertEqual(self.plan.read_bytes(), before.replace(b"- Current Phase: **1 design** since May", b"- Current Phase: 2"))
        self.assertEqual(self.begin("two").returncode, 0)

    def test_a_missing_configured_file_is_told_and_another_is_not_used(self):
        self.write()
        (self.root / "ops.json").write_text(json.dumps(dict(json.loads((self.root / "ops.json").read_text(encoding="utf-8")),
                                                            project={"plan_file": "docs/plan.md"})), encoding="utf-8")
        self.item("one", 1)
        self.assertIn("is missing", self.begin("one").stderr)


if __name__ == "__main__":
    unittest.main()

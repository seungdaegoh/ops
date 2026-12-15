"""Plan view headings (item number, project code, status mark) and the output folder of a work (leader requests T-251, T-252)."""
import json
import unittest
from pathlib import Path

from ops_core.plan import PlanStore, project, render_todo
from ops_core.plan.view import STATUS_MARKS

from tests.helpers import TempRoot
from tests.test_step_commands import StepCommandTest


def item(name, status="ready", **extra):
    return dict({"id": name, "title": "title " + name, "status": status, "acceptance": ["%s is done" % name]}, **extra)


class HeadingTest(unittest.TestCase):
    def test_heading_has_the_mark_the_number_the_code_and_ends_with_the_id(self):
        text = render_todo([item("RU-P3-T-188", "completed", number=1, project="RU"), item("X-2", number=2)], "ZZ")
        self.assertIn("## %s T01 [RU] title RU-P3-T-188 (RU-P3-T-188)" % STATUS_MARKS["completed"], text)
        self.assertIn("## %s T02 [ZZ] title X-2 (X-2)" % STATUS_MARKS["ready"], text)
        self.assertNotIn(" — ", text)

    def test_a_table_of_contents_comes_before_the_items(self):
        text = render_todo([item("A", number=1), item("B", "blocked", number=2)], "P")
        head, body = text.split("\n## ", 1)
        self.assertIn("| No. | Status | Title |", head)
        self.assertIn("| T01 [P] | %s ready | title A |" % STATUS_MARKS["ready"], head)
        self.assertIn("| T02 [P] | %s blocked | title B |" % STATUS_MARKS["blocked"], head)

    def test_without_a_code_only_the_number_is_shown_and_an_empty_plan_has_no_table(self):
        self.assertIn("## %s T01 title A (A)" % STATUS_MARKS["ready"], render_todo([item("A", number=1)]))
        self.assertNotIn("| No. |", render_todo([]))

    def test_items_made_before_numbers_existed_are_numbered_by_their_order(self):
        text = render_todo([item("A"), item("B")], "P")
        self.assertIn("T01 [P] title A", text)
        self.assertIn("T02 [P] title B", text)


class NumberingTest(TempRoot):
    def test_numbers_are_given_once_and_count_per_project(self):
        self.settings["project"] = {"code": "RU"}
        store = PlanStore(self.ctx())
        a = store.upsert(item("A"), self.ctx().now)
        b = store.upsert(item("B"), self.ctx().now)
        other = store.upsert(item("C", project="NO"), self.ctx().now)
        self.assertEqual((a["number"], a["project"], b["number"], other["number"], other["project"]), (1, "RU", 2, 1, "NO"))
        again = store.upsert(dict(item("A"), title="renamed"), self.ctx().now)
        self.assertEqual((again["number"], again["project"]), (1, "RU"))
        third = store.upsert(item("D"), self.ctx().now)
        self.assertEqual(third["number"], 3)

    def test_no_code_means_one_sequence_and_no_project_on_the_item(self):
        store = PlanStore(self.ctx())
        first, second = store.upsert(item("A"), self.ctx().now), store.upsert(item("B"), self.ctx().now)
        self.assertEqual((first["number"], second["number"]), (1, 2))
        self.assertNotIn("project", first)


class TargetTest(TempRoot):
    def test_the_target_is_the_item_then_the_setting_then_a_folder_named_after_the_project(self):
        ctx = self.ctx()
        self.assertEqual(project.target_for(ctx), ctx.root.resolve() / project.folder_name(ctx.root.name))
        self.settings["project"] = {"name": "My Project!"}
        self.assertEqual(project.target_for(self.ctx()), self.ctx().root.resolve() / "My-Project")
        self.settings["project"] = {"name": "x", "target": "out"}
        self.assertEqual(project.target_for(self.ctx()), self.ctx().root.resolve() / "out")
        self.assertEqual(project.target_for(self.ctx(), [{"target": "elsewhere/here"}]), self.ctx().root.resolve() / "elsewhere/here")

    def test_a_target_that_is_a_file_is_refused(self):
        (self.root / "out").write_text("a file", encoding="utf-8")
        self.settings["project"] = {"target": "out"}
        with self.assertRaisesRegex(ValueError, "not a folder"):
            project.ensure_target(self.ctx())


class StepTargetTest(StepCommandTest):
    def test_an_autonomous_step_creates_and_reports_the_folder_once(self):
        self.settings["project"] = {"name": "Demo"}
        first = self.ok("step", "begin", "work", "--task", "T-1")
        self.assertEqual(Path(first["target"]), self.root.resolve() / "Demo")
        self.assertTrue(first["target_created"] and (self.root / "Demo").is_dir())
        again = self.ok("step", "begin", "work", "--task", "T-1", now="2026-11-30T09:05:00")
        self.assertFalse(again["target_created"])
        self.assertEqual(self.ok("status")["project"]["target"], first["target"])

    def test_an_item_target_wins_and_a_conversation_makes_no_folder(self):
        self.settings["project"] = {"name": "Demo"}
        self.ok("plan", "upsert", "--item", json.dumps(item("T-2", target="results/t2")))
        self.assertEqual(Path(self.ok("step", "begin", "work", "--task", "T-2")["target"]), self.root.resolve() / "results/t2")
        self.ok("step", "end", "work", now="2026-11-30T09:10:00")
        self.ok("step", "begin", "talk", now="2026-11-30T09:20:00")
        self.assertFalse((self.root / "Demo").exists())

    def test_a_target_that_is_a_file_starts_nothing(self):
        (self.root / "out").write_text("x", encoding="utf-8")
        self.settings["project"] = {"target": "out"}
        refused = self.cli("step", "begin", "work", "--task", "T-3")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("not a folder", refused.stderr)
        self.assertEqual(self.cli("work", "list", "--all").stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()

"""ops.json `plan.file`: the user keeps the plan file wherever they want, also outside the workspace."""
import json
import os

from tests.test_plugins import PluginCase


class PlanFileTest(PluginCase):
    def stored(self):
        return json.loads((self.root / "ops.json").read_text(encoding="utf-8"))

    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)

    def choose(self, value):
        data = self.stored()
        data.setdefault("plan", {})["file"] = value
        (self.root / "ops.json").write_text(json.dumps(data), encoding="utf-8")

    def test_the_chosen_file_wins_over_the_plugins_and_survives_removal(self):
        folder = self.make(plan_source="todo.md")
        self.choose("../shared-todo.md")
        outside = self.root.parent / "shared-todo.md"
        self.add(folder, "--approve-plan")
        shown = self.ok("plan", "show")
        self.assertEqual((shown["owner"], shown["core_may_write"]), ("check", False))
        self.assertEqual(os.path.realpath(shown["source"]), os.path.realpath(str(outside)))
        self.assertFalse(outside.exists())                      # Core does not write an owned file
        self.assertIn("add the folder", shown["note"])          # an agent given only the workspace cannot reach it
        self.assertIn("add the folder", self.ok("status")["plan"]["note"])
        self.ok("plugin", "remove", "check")
        self.assertEqual(self.stored()["plan"], {"file": "../shared-todo.md"})

    def test_the_file_may_be_chosen_after_the_plan_was_handed_over(self):
        folder = self.make(plan_source="todo.md")
        self.add(folder, "--approve-plan")
        self.choose("board/todo.md")
        self.assertEqual(os.path.realpath(self.ok("plan", "show")["source"]), os.path.realpath(str(self.root / "board/todo.md")))
        self.assertNotIn("note", self.ok("plan", "show"))
        self.ok("plugin", "remove", "check")
        self.assertEqual(self.stored()["plan"], {"file": "board/todo.md"})

    def test_a_hand_written_file_is_kept_while_core_owns_the_plan(self):
        mine = self.root / "mine.md"
        mine.write_text("# mine\n", encoding="utf-8")
        self.choose("mine.md")
        self.assertEqual(self.cli("setup").returncode, 0)
        self.assertEqual(mine.read_text(encoding="utf-8"), "# mine\n")

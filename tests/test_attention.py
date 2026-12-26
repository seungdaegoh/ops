"""A changed stack or plugin that needs a yes is reported where the agent looks, so that `talk` asks the user."""
import json

from tests.test_plugins import PluginCase


def make_skill(folder, name):
    path = folder / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\nname: %s\ndescription: d\n---\nbody\n" % name, encoding="utf-8")


class AttentionTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)

    def waiting(self):
        return self.ok("status")["attention"]

    def stack(self):
        folder = self.root / "pack"
        make_skill(folder / "skills", "report")
        (folder / "stack.json").write_text(json.dumps({"name": "pack", "api_version": 1, "sources": [{"skills": ["skills"]}]}), encoding="utf-8")
        self.ok("stack", "attach", str(folder))
        return folder

    def test_nothing_changed_nothing_is_asked(self):
        self.stack()
        self.add(self.make())
        self.assertEqual(self.waiting(), [])
        self.assertNotIn("attention", self.ok("step", "begin", "talk"))

    def test_a_changed_stack_json_is_asked_until_it_is_applied(self):
        folder = self.stack()
        make_skill(folder / "more", "extra")
        (folder / "stack.json").write_text(json.dumps({"name": "pack", "api_version": 1, "sources": [{"skills": ["skills", "more"]}]}), encoding="utf-8")
        self.assertEqual([(row["about"], row["on_yes"]) for row in self.waiting()], [("stack pack", "stack sync")])
        self.assertIn("ask user:   stack pack", self.cli("checkup").stdout)
        self.assertEqual(self.ok("step", "begin", "talk")["attention"], self.waiting())
        self.ok("stack", "sync")
        self.assertEqual(self.waiting(), [])

    def test_a_new_skill_alone_is_not_a_question(self):
        folder = self.stack()
        make_skill(folder / "skills", "second")
        self.assertEqual(self.waiting(), [])

    def test_a_changed_plugin_names_the_files_until_it_is_approved(self):
        folder = self.make()
        self.add(folder)
        self.change(self.code_file(folder))
        row, = self.waiting()
        self.assertEqual(row["about"], "plugin check")
        self.assertEqual(row["files"], [self.code_file(folder).relative_to(folder).as_posix()])
        self.assertEqual(self.ok("step", "begin", "talk")["attention"], [row])
        self.add(folder)
        self.assertEqual(self.waiting(), [])

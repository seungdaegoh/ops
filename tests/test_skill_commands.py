"""`skill command`: chosen attached skills become commands; the user's own files are never touched."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ops_core.cli import main


def run(root, *args):
    text = io.StringIO()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(io.StringIO()):
        code = main(["--root", str(root), *args])
    return code, text.getvalue()


def ok(root, *args):
    code, text = run(root, *args)
    assert code == 0, text
    return json.loads(text) if text.lstrip().startswith("{") else text


class SkillCommandTest(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve() / "project"
        for name in ("think-tasks", "run-tasks"):
            folder = self.root / "library" / "skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text("---\nname: %s\ndescription: does %s\n---\ntext\n" % (name, name), encoding="utf-8")
        ok(self.root, "setup")
        ok(self.root, "stack", "attach", "library")

    def pointer(self, tool, name):
        return self.root / tool / "skills" / name / "SKILL.md"

    def test_add_keeps_the_users_file_and_detach_removes_only_ours(self):
        mine = self.pointer(".claude", "run-tasks")
        mine.parent.mkdir(parents=True)
        mine.write_text("my own command\n", encoding="utf-8")
        done = ok(self.root, "skill", "command", "add", "think-tasks", "run-tasks")
        self.assertEqual(done["kept_user_files"], [str(mine)])
        self.assertEqual(len(done["installed"]), 3)
        text = self.pointer(".agents", "think-tasks").read_text(encoding="utf-8")
        self.assertIn("name: think-tasks\n", text)
        self.assertEqual([row["name"] for row in ok(self.root, "skill", "command", "list")["commands"]],
                         ["run-tasks", "think-tasks"])
        self.assertEqual(len(ok(self.root, "stack", "detach", "library")["removed_commands"]), 3)
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own command\n")
        self.assertFalse(self.pointer(".agents", "think-tasks").exists())
        self.assertTrue(self.pointer(".claude", "talk").exists())

    def test_unknown_and_reserved_names_are_refused(self):
        for name in ("nothing", "talk", "../x"):
            code, _ = run(self.root, "skill", "command", "add", name)
            self.assertNotEqual(code, 0, name)

    def test_remove_named(self):
        ok(self.root, "skill", "command", "add", "think-tasks")
        self.assertEqual(len(ok(self.root, "skill", "command", "remove", "think-tasks")["removed"]), 2)
        self.assertEqual(ok(self.root, "skill", "command", "list")["commands"], [])

    def test_setup_links_to_the_existing_installation_from_its_ancestor_todo(self):
        ancestor = self.root.parent
        todo = ancestor / "todo.md"
        todo.write_text("# Shared todo\n", encoding="utf-8")
        mine = ancestor / ".claude/skills/talk/SKILL.md"
        mine.parent.mkdir(parents=True)
        mine.write_text("my own talk\n", encoding="utf-8")
        ok(self.root, "skill", "command", "add", "think-tasks")

        settings = self.root / "ops.json"
        config = json.loads(settings.read_text(encoding="utf-8"))
        config["plan"] = {"file": "../todo.md"}
        settings.write_text(json.dumps(config), encoding="utf-8")
        ok(self.root, "setup")
        ok(self.root, "setup")

        talk = ancestor / ".agents/skills/talk/SKILL.md"
        extension = ancestor / ".agents/skills/think-tasks/SKILL.md"
        self.assertIn("project/ops/skills/talk/SKILL.md", talk.read_text(encoding="utf-8"))
        linked = extension.read_text(encoding="utf-8")
        self.assertIn("project/library/skills/think-tasks/SKILL.md", linked)
        self.assertIn("cd project && ", linked)
        self.assertIn("--root .", linked)
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own talk\n")
        self.assertEqual(todo.read_text(encoding="utf-8"), "# Shared todo\n")
        self.assertFalse((ancestor / "ops.json").exists())

        ok(self.root, "skill", "command", "add", "run-tasks")
        self.assertTrue((ancestor / ".claude/skills/run-tasks/SKILL.md").is_file())
        ok(self.root, "stack", "detach", "library")
        self.assertFalse(extension.exists())
        self.assertFalse((ancestor / ".claude/skills/run-tasks/SKILL.md").exists())
        self.assertTrue(talk.exists())


if __name__ == "__main__":
    unittest.main()

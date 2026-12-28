"""What was connected and removed stays readable, and an external command leaves its exit code."""
import sys
import unittest

from tests.helpers import make_plugin
from tests.test_plugins import PluginCase


class ConnectionsTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)

    def history(self):
        return [(row["kind"], row["action"], row["name"]) for row in self.ok("trace", "connections")["connections"]]

    def test_every_stack_and_plugin_change_leaves_one_line(self):
        folder = self.root / "library" / "skills" / "report"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: report\ndescription: d\n---\nbody\n", encoding="utf-8")
        for args in (("attach", str(self.root / "library")), ("disable", "library"), ("enable", "library"),
                     ("sync",), ("detach", "library")):
            self.ok("stack", *args) if args[0] != "sync" else self.assertEqual(self.cli("stack", *args).returncode, 0)
        plugin = make_plugin(self.root / "hook-kit", "hook-kit", steps=("work",), module=(
            "def done(event, ctx, payload):\n    raise RuntimeError('boom')\n"
            "def register(registry):\n    registry.on('ledger.synced', done)\n"))
        self.add(plugin)
        self.assertEqual(self.cli("ledger", "sync").returncode, 0)
        self.ok("plugin", "remove", "hook-kit")
        seen = self.history()
        self.assertEqual([row for row in seen if row[0] == "stack"],
                         [("stack", action, "library") for action in ("attach", "disable", "enable", "sync", "detach")])
        self.assertEqual([row[1] for row in seen if row[0] == "plugin" and row[1] != "hook"], ["add", "remove"])
        hooks = [row for row in self.ok("trace", "connections")["connections"] if row["action"] == "hook"]
        self.assertEqual({row["state"] for row in hooks}, {"failed"})

    def test_an_external_command_leaves_its_name_and_exit_code_and_no_code_or_prompt(self):
        done = self.cli("work", "exec", "work", "--", sys.executable, "-c", "raise SystemExit(3)  # SECRET")
        self.assertEqual(done.returncode, 3)
        work = next(p.name for p in (self.root / "ops" / "work").iterdir() if p.is_dir())
        shown = self.cli("trace", "show", work).stdout
        self.assertIn('"exit_code": 3', shown)
        self.assertNotIn("SECRET", shown)


if __name__ == "__main__":
    unittest.main()

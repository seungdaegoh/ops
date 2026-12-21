"""`plugin draft` and the structure check of role skills."""
import json
import unittest

from tests.test_plugins import PluginCase


class DraftTest(PluginCase):
    def fill(self, folder):
        for file in folder.glob("skills/*/SKILL.md"):
            file.write_text(file.read_text(encoding="utf-8").replace("TODO:", "Done:"), encoding="utf-8")

    def test_only_the_asked_roles_are_drafted_and_nothing_is_registered(self):
        made = self.ok("plugin", "draft", "weekly", "--role", "diagnose", "--role", "solve")
        folder = self.root / "weekly"
        self.assertEqual(sorted(p.name for p in (folder / "skills").iterdir()), ["diagnose-weekly", "solve-weekly"])
        self.assertFalse(made["registered"])
        self.assertEqual(self.listed(), {})
        refused = self.cli("plugin", "inspect", str(folder))
        self.assertIn("placeholder", refused.stderr + refused.stdout)
        self.fill(folder)
        self.assertEqual(self.ok("plugin", "inspect", str(folder))["warnings"], [])
        self.add(folder)
        self.assertEqual(self.listed(), {"weekly": "active"})

    def test_existing_files_and_role_conflicts_are_kept(self):
        self.ok("plugin", "draft", "weekly", "--role", "diagnose")
        mine = self.root / "weekly/plugin.json"
        before = mine.read_bytes()
        self.assertNotEqual(self.cli("plugin", "draft", "weekly", "--role", "solve").returncode, 0)
        self.assertEqual(mine.read_bytes(), before)
        self.fill(self.root / "weekly")
        self.add(self.root / "weekly")
        refused = self.cli("plugin", "draft", "other", "--role", "diagnose")
        self.assertIn("only one can be installed", refused.stderr + refused.stdout)
        self.assertFalse((self.root / "other").exists())

    def test_a_missing_reference_is_named(self):
        self.ok("plugin", "draft", "weekly", "--role", "diagnose")
        folder = self.root / "weekly"
        self.fill(folder)
        skill = folder / "skills/diagnose-weekly/SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "Read references/table.md and [the log](../../x.md).\n", encoding="utf-8")
        refused = self.cli("plugin", "inspect", str(folder))
        text = refused.stderr + refused.stdout
        self.assertIn("references/table.md does not exist", text)
        self.assertIn("leaves the role folder", text)

    def test_an_older_plugin_only_gets_warnings(self):
        folder = self.make(roles=("diagnose",))
        self.assertTrue(self.ok("plugin", "inspect", str(folder))["warnings"])
        self.add(folder)


if __name__ == "__main__":
    unittest.main()

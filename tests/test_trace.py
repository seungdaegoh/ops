"""The program records which instruction texts a work was given, and shows them by work id or plan item."""
import hashlib
import json
import unittest
from pathlib import Path

from tests.test_plugins import PluginCase


class TraceTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)

    def test_the_procedure_and_a_stack_skill_are_recorded_with_their_hash(self):
        folder = self.root / "library" / "skills" / "report"
        folder.mkdir(parents=True)
        skill = folder / "SKILL.md"
        skill.write_text("---\nname: report\ndescription: d\n---\nSECRET-BODY\n", encoding="utf-8")
        self.ok("stack", "attach", str(self.root / "library"))
        self.ok("plan", "upsert", "--item", json.dumps({"id": "a", "title": "a", "status": "ready", "acceptance": "done"}))
        work = self.ok("step", "begin", "work", "--task", "a")["work_id"]
        self.ok("skill", "show", "report", "--work", work)
        self.ok("skill", "show", "report", "--work", work)
        shown = self.ok("trace", "show", work)["works"][0]["instructions"]
        self.assertEqual([(row["source"], row["level"]) for row in shown], [("core", "program"), ("stack", "program")])
        self.assertEqual(shown[1]["sha256"], hashlib.sha256(skill.read_bytes()).hexdigest())
        self.assertEqual(shown[0]["sha256"], hashlib.sha256(Path(shown[0]["path"]).read_bytes()).hexdigest())
        self.assertNotIn("SECRET-BODY", self.cli("trace", "show", "--task", "a").stdout)
        self.assertEqual(self.ok("trace", "show", "--task", "a")["works"][0]["work_id"], work)
        self.assertNotEqual(self.cli("skill", "show", "report", "--work", "W-none").returncode, 0)


if __name__ == "__main__":
    unittest.main()

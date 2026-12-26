"""The program records which instruction texts a work was given, and shows them by work id or plan item."""
import hashlib
import json
import unittest
from pathlib import Path

from tests.helpers import make_plugin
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


    def test_plugin_checks_are_recorded_also_when_they_fail(self):
        folder = make_plugin(self.root / "check-kit", "check-kit", steps=("work",), points=["verify"], module=(
            "def check(ctx, request):\n    raise RuntimeError('boom')\n"
            "def register(registry):\n    registry.add_stage_handler('verify', check)\n"))
        self.add(folder)
        work = self.ok("step", "begin", "work")["work_id"]
        self.cli("step", "verify", "work", "--criteria", "met")
        shown = self.ok("trace", "show", work)["works"][0]
        self.assertEqual([(c["plugin"], c["point"], c["state"]) for c in shown["calls"]], [("check-kit", "verify", "failed")])
        self.assertGreater(len({r["name"] for r in shown["instructions"]}), 1)


    def test_a_plugin_hook_is_recorded_and_the_work_stays_finished(self):
        folder = make_plugin(self.root / "hook-kit", "hook-kit", steps=("work",), module=(
            "def done(event, ctx, payload):\n    pass\n"
            "def register(registry):\n    registry.on('work.finished', done)\n"))
        self.add(folder)
        work = self.ok("step", "begin", "work")["work_id"]
        self.cli("step", "end", "work", "--outcome", "failed", "--note", "x")
        shown = self.ok("trace", "show", work)["works"][0]
        self.assertIn(("hook-kit", "work.finished", "ok"), [(c["plugin"], c["point"], c["state"]) for c in shown["calls"]])
        self.assertEqual(shown["status"], "failed")

    def test_a_marked_work_without_a_record_is_not_completed(self):
        work = self.ok("step", "begin", "work")["work_id"]
        log = next(self.root.rglob(work + "/events.jsonl"))
        kept = [line for line in log.read_text(encoding="utf-8").splitlines() if "instructions handed over" not in line]
        log.write_text("\n".join(kept) + "\n", encoding="utf-8")
        done = self.cli("step", "end", "work")
        self.assertIn("no record of the instructions", done.stderr)


if __name__ == "__main__":
    unittest.main()

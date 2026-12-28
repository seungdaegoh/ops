"""The program records which instruction texts a work was given, and shows them by work id or plan item."""
import hashlib
import json
import stat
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

    def test_a_hook_past_the_time_limit_is_left_behind_and_recorded(self):
        self.settings["check_timeout_seconds"] = 1
        folder = make_plugin(self.root / "slow-kit", "slow-kit", steps=("work",), module=(
            "import time\n"
            "def done(event, ctx, payload):\n    time.sleep(30)\n"
            "def register(registry):\n    registry.on('work.finished', done)\n"))
        self.add(folder)
        work = self.ok("step", "begin", "work")["work_id"]
        ended = self.cli("step", "end", "work", "--outcome", "failed", "--note", "x")
        self.assertIn("did not finish within 1 seconds", ended.stderr)
        shown = self.ok("trace", "show", work)["works"][0]
        self.assertIn(("slow-kit", "work.finished", "timeout"), [(c["plugin"], c["point"], c["state"]) for c in shown["calls"]])
        self.assertEqual(shown["status"], "failed")

    def test_a_marked_work_without_a_record_is_not_completed(self):
        work = self.ok("step", "begin", "work")["work_id"]
        log = next(self.root.rglob(work + "/events.jsonl"))
        kept = [line for line in log.read_text(encoding="utf-8").splitlines() if "instructions handed over" not in line]
        log.write_text("\n".join(kept) + "\n", encoding="utf-8")
        done = self.cli("step", "end", "work")
        self.assertIn("no record of the instructions", done.stderr)

    def stack_skill(self, body):
        skill = self.root / "library" / "skills" / "report" / "SKILL.md"
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text("---\nname: report\ndescription: d\n---\n%s\n" % body, encoding="utf-8")
        return skill

    def events(self, work):
        return next(self.root.rglob(work + "/events.jsonl"))

    def test_a_skill_changed_during_the_work_leaves_both_hashes(self):
        self.stack_skill("one")
        self.ok("stack", "attach", str(self.root / "library"))
        work = self.ok("step", "begin", "work")["work_id"]
        self.ok("skill", "show", "report", "--work", work)
        self.stack_skill("two SECRET-TWO")
        self.ok("skill", "show", "report", "--work", work)
        shown = self.ok("trace", "show", work)["works"][0]["instructions"]
        self.assertEqual(len({r["sha256"] for r in shown if r["name"] == "report"}), 2)
        self.assertNotIn("SECRET-TWO", self.events(work).read_text(encoding="utf-8"))

    def test_a_cut_line_does_not_stop_the_record(self):
        self.stack_skill("one")
        self.ok("stack", "attach", str(self.root / "library"))
        work = self.ok("step", "begin", "work")["work_id"]
        with self.events(work).open("a", encoding="utf-8") as stream:
            stream.write('{"event_type": "checkp')                 # a process stopped while writing
        self.ok("skill", "show", "report", "--work", work)
        self.ok("skill", "show", "report", "--work", work)
        names = [r["name"] for r in self.ok("trace", "show", work)["works"][0]["instructions"]]
        self.assertEqual(names.count("report"), 1, names)

    def test_a_work_from_before_the_record_is_read_and_completed(self):
        work = self.ok("step", "begin", "work")["work_id"]
        log = self.events(work)
        kept = [line for line in log.read_text(encoding="utf-8").splitlines() if "instructions" not in line]
        log.write_text("\n".join(kept) + "\n", encoding="utf-8")
        self.assertEqual(self.ok("trace", "show", work)["works"][0]["instructions"], [])
        self.ok("step", "verify", "work", "--criteria", "met")
        self.ok("step", "end", "work")

    def test_plugin_code_does_not_run_when_it_cannot_be_recorded(self):
        marker = self.root / "ran"
        folder = make_plugin(self.root / "mark-kit", "mark-kit", steps=("work",), points=["verify"], module=(
            "def check(ctx, request):\n    open(%r, 'w').close()\n    return {'status': 'pass'}\n"
            "def register(registry):\n    registry.add_stage_handler('verify', check)\n" % str(marker)))
        self.add(folder)
        work = self.ok("step", "begin", "work")["work_id"]
        log = self.events(work)
        log.chmod(stat.S_IREAD)
        try:
            self.assertNotEqual(self.cli("step", "verify", "work", "--criteria", "met").returncode, 0)
            self.assertFalse(marker.exists())
        finally:
            log.chmod(stat.S_IREAD | stat.S_IWRITE)

    def test_role_code_is_recorded_with_its_outcome_and_two_plugins_stay_apart(self):
        good = make_plugin(self.root / "plan-kit", "plan-kit", roles=("plan",), points=["role"], module=(
            "def register(registry):\n    registry.add_stage_handler('role', lambda ctx, request: {'n': 1})\n"))
        bad = make_plugin(self.root / "solve-kit", "solve-kit", roles=("diagnose",), points=["role"], module=(
            "def role(ctx, request):\n    raise RuntimeError('boom')\n"
            "def register(registry):\n    registry.add_stage_handler('role', role)\n"))
        self.add(good)
        self.add(bad)
        work = self.ok("step", "begin", "work")["work_id"]
        common = ("--option", "1", "--reason", "known", "--input", "v1", "--use-code")
        ticket = self.ok("step", "role", work, "plan", *common)
        self.ok("step", "collect", work, ticket["dispatch_id"], "--extension", "evidence")
        self.assertNotEqual(self.cli("step", "role", work, "diagnose-work", *common).returncode, 0)
        calls = self.ok("trace", "show", work)["works"][0]["calls"]
        self.assertEqual([(c["plugin"], c["point"], c["state"]) for c in calls],
                         [("plan-kit", "role", "ok"), ("solve-kit", "role", "failed")])


if __name__ == "__main__":
    unittest.main()

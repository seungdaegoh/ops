"""`plugin add|list|remove`: only the approved files run, a changed plugin fails closed, and a start that cannot run is undone."""
import json
import unittest

from ops_core.ext.registry import Registry
from tests.helpers import make_plugin
from tests.test_rounds import CommandCase

PASS = '''
def verify(ctx, request):
    return {"status": "pass", "score": 1}

def register(registry):
    registry.add_stage_handler("verify", verify)
'''
FAIL = PASS.replace('{"status": "pass", "score": 1}', '{"status": "fail", "message": "not yet"}')
BEGIN_FAILS = '''
def begin(ctx, request):
    raise RuntimeError("no data source")

def register(registry):
    registry.add_stage_handler("begin", begin)
'''


class PluginCase(CommandCase):
    def make(self, name="check", module=PASS, points=("verify",), **extra):
        return make_plugin(self.root / name, name, module=module, points=points, **extra)

    def sha(self, folder):
        return self.ok("plugin", "inspect", str(folder))["sha256"]

    def add(self, folder, *more):
        return self.ok("plugin", "add", str(folder), "--approve", self.sha(folder), *more)

    def code_file(self, folder):
        return next((folder / "src").glob("*/__init__.py"))

    def change(self, path):
        path.write_bytes(path.read_bytes() + b"\n")

    def listed(self):
        return {row["name"]: row["status"] for row in self.ok("plugin", "list")["plugins"]}

    def nothing_open(self):
        found = self.open_sessions()
        self.assertEqual((found["open_works"], found.get("open_sessions", [])), ([], []), found)


class ApprovalTest(PluginCase):
    def test_p09_nothing_is_imported_without_the_approved_digest(self):
        marker = self.root / "imported"
        folder = self.make(module="open(%r, 'w').close()\n" % str(marker) + PASS)
        self.assertEqual(self.cli("plugin", "add", str(folder)).returncode, 2)           # --approve is required
        refused = self.cli("plugin", "add", str(folder), "--approve", "0" * 64)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.sha(folder)                                                                  # inspect only reads
        self.assertFalse(marker.exists())
        self.assertEqual(self.listed(), {})

    def test_the_code_must_do_what_plugin_json_declares(self):
        for name, module, points in (("silent", "def register(registry):\n    pass\n", ("verify",)), ("extra", PASS, ())):
            folder = self.make(name, module, points)
            refused = self.cli("plugin", "add", str(folder), "--approve", self.sha(folder))
            self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertEqual(self.listed(), {})

    def test_stage_handlers_come_only_from_a_plugin(self):
        with self.assertRaises(ValueError):
            Registry().add_stage_handler("verify", print)

    def test_a_folder_is_a_stack_or_a_plugin(self):
        folder = self.make()
        self.add(folder)
        refused = self.cli("stack", "attach", str(folder))
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("plugin add", refused.stderr)


class BrokenTest(PluginCase):
    def test_p06_changed_code_breaks_the_plugin_and_completion_is_refused(self):
        folder = self.make()
        self.add(folder)
        self.begin()
        self.ok("step", "verify", "work", "--criteria", "met")
        self.change(self.code_file(folder))
        self.assertEqual(self.listed(), {"check": "broken"})
        self.assertIn("check", [row["name"] for row in self.ok("status")["plugins"] if row["status"] == "broken"])
        refused = self.cli("step", "end", "work")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("changed since they were approved", refused.stderr)
        self.assertEqual(self.complete_item().returncode, 1)
        self.ok("step", "end", "work", "--outcome", "failed")                             # closing without success stays possible
        self.nothing_open()

    def test_a_missing_folder_is_broken_until_removed(self):
        folder = self.make()
        self.add(folder)
        folder.rename(self.root / "gone")
        self.assertEqual(self.listed(), {"check": "broken"})
        self.begin_refused()
        self.assertEqual(self.cli("plugin", "remove", "check").returncode, 0)
        self.begin()

    def begin_refused(self):
        self.ok("plan", "upsert", "--item", json.dumps({"id": "T-9", "title": "x", "status": "ready", "acceptance": ["a"]}))
        refused = self.cli("step", "begin", "work", "--task", "T-9")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.nothing_open()

    def test_p10_every_approved_skill_is_handed_over_and_recorded(self):
        for name in ("one", "two"):
            self.add(make_plugin(self.root / name, name, roles=("improve",)))
        begun = self.begin()
        self.assertEqual([row["name"] for row in begun["plugins"]], ["one", "two"])
        for row in begun["plugins"]:
            self.assertIn("METHOD improve of %s" % row["name"], row["skills"][0]["text"])
        events = "".join(path.read_text(encoding="utf-8") for path in self.root.glob("ops/work/*/events.jsonl"))
        for row in begun["plugins"]:
            self.assertIn("%s/improve %s" % (row["name"], row["skills"][0]["sha256"]), events)

    def test_p11_a_changed_skill_is_not_handed_over(self):
        folder = make_plugin(self.root / "one", "one", roles=("improve",))
        self.add(folder)
        self.change(folder / "skills" / "improve-one" / "SKILL.md")
        self.ok("plan", "upsert", "--item", json.dumps({"id": "T-1", "title": "x", "status": "ready", "acceptance": ["a"]}))
        refused = self.cli("step", "begin", "work", "--task", "T-1")
        self.assertEqual(refused.returncode, 1)
        self.assertNotIn("METHOD", refused.stdout + refused.stderr)
        self.assertIn("changed since they were approved", refused.stderr)

    def test_p29_two_diagnose_skills_for_one_step_are_refused(self):
        self.add(make_plugin(self.root / "one", "one", roles=("diagnose",)))
        other = make_plugin(self.root / "two", "two", roles=("diagnose",))
        refused = self.cli("plugin", "add", str(other), "--approve", self.sha(other))
        self.assertEqual(refused.returncode, 1)
        self.assertIn("'diagnose'", refused.stderr)


class BeginAndLimitTest(PluginCase):
    def test_a_failed_begin_check_leaves_nothing_started(self):
        self.add(self.make(module=BEGIN_FAILS, points=("begin",)))
        self.ok("plan", "upsert", "--item", json.dumps({"id": "T-1", "title": "x", "status": "ready", "acceptance": ["a"]}))
        refused = self.cli("step", "begin", "work", "--task", "T-1")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("no data source", refused.stderr)
        self.nothing_open()

    def test_work_at_the_round_limit_is_closed_as_failed_with_its_time(self):
        self.add(self.make(module=FAIL))
        self.begin()
        for _ in range(3):
            last = self.ok("step", "verify", "work", "--criteria", "met", code=1)
        self.assertEqual(last["next"]["outcome"], "failed")
        self.ok("step", "verify", "work", "--criteria", "met", code=3)
        self.assertEqual(self.cli("step", "end", "work").returncode, 1)
        self.ok("step", "end", "work", "--outcome", "failed")
        self.nothing_open()

    def test_no_budget_left_ends_the_rounds(self):
        self.add(self.make(module=FAIL))
        self.begin()
        self.assertEqual(self.cli("ledger", "record", "--id", "big", "--tokens", "1000000000", "--hours", "0",
                                  "--source", "test").returncode, 0)
        out = self.ok("step", "verify", "work", "--criteria", "met", code=3)
        self.assertEqual((out["rounds_left"], out["next"]["outcome"]), (0, "failed"))


class ConversationTest(PluginCase):
    def test_a_checked_conversation_needs_a_pass_only_when_it_made_a_file(self):
        self.add(self.make(module=PASS))
        self.ok("step", "begin", "talk")
        self.ok("step", "end", "talk")
        self.ok("plan", "upsert", "--item", json.dumps({"id": "T-1", "title": "x", "status": "ready", "acceptance": ["a"], "target": "out"}))
        begun = self.ok("step", "begin", "talk", "--task", "T-1")
        with open(begun["target"] + "/report.md", "w", encoding="utf-8") as stream:
            stream.write("made in the conversation\n")
        refused = self.cli("step", "end", "talk")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("step verify talk", refused.stderr)
        self.ok("step", "verify", "talk", "--criteria", "met")
        self.ok("step", "end", "talk")


class SkillUseTest(PluginCase):
    def passed(self):
        self.add(make_plugin(self.root / "one", "one", roles=("improve",)))
        work_id = self.begin()["work_id"]
        self.follow(work_id, "improve-result")
        self.ok("step", "verify", "work", "--criteria", "met")
        return work_id

    def events(self):
        return "".join(path.read_text(encoding="utf-8") for path in self.root.glob("ops/work/*/events.jsonl"))

    def test_no_note_about_a_skill_is_needed_to_complete(self):
        self.passed()
        self.ok("step", "end", "work")
        self.assertNotIn("skill_use", self.events())

    def test_a_note_about_a_skill_is_kept_and_is_no_pass(self):
        self.add(make_plugin(self.root / "one", "one", roles=("improve",)))
        wid = self.begin()["work_id"]
        refused = self.cli("step", "end", "work", "--applied", "one/improve: used")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.follow(wid, "improve-result")
        self.ok("step", "verify", "work", "--criteria", "met")
        self.ok("step", "end", "work", "--applied", "one/improve: passed the first time")
        self.assertIn("passed the first time", self.events())


class PlanFileTest(PluginCase):
    def test_a_plugin_may_keep_the_plan_only_with_its_own_approval(self):
        self.assertEqual(self.cli("setup").returncode, 0)
        folder = self.make(plan_source="board.md")
        self.assertIsNone(self.add(folder)["plan"])
        self.assertEqual(self.add(folder, "--approve-plan")["plan"], {"owner": "check", "source": "board.md"})
        refused = self.cli("plan", "upsert", "--item", json.dumps({"id": "t", "title": "x", "status": "planned", "acceptance": ["y"]}))
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(self.cli("plugin", "remove", "check").returncode, 0)
        self.assertEqual(self.ok("plan", "show")["owner"], "core")
        self.assertEqual(self.cli("plan", "upsert", "--item",
                                  json.dumps({"id": "t", "title": "x", "status": "planned", "acceptance": ["y"]})).returncode, 0)


if __name__ == "__main__":
    unittest.main()

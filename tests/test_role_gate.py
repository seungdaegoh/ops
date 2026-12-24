"""Required roles: the order is enforced, a result counts only for its round, and interrupted roles are recoverable."""
import json

from tests.test_plugins import PluginCase

ROLE_CODE = '''
def register(registry):
    registry.add_stage_handler("role", lambda ctx, request: {"n": 1})
'''


class Base(PluginCase):
    def role(self, wid, procedure, option=1, *more):
        return self.ok("step", "role", wid, procedure, "--input", "v1", "--option", str(option), "--reason", "r", *more)

    def collect(self, wid, ticket, *more):
        return self.ok("step", "collect", wid, ticket["dispatch_id"], *(more or ("--extension", "evidence")))

    def check(self, criteria):
        return self.cli("step", "verify", "work", "--criteria", criteria, "--artifact", "out.txt",
                        *(("--cause", "clear") if criteria == "unmet" else ()))


class OrderTest(Base):
    def setUp(self):
        super().setUp()
        (self.root / "out.txt").write_text("x")

    def test_named_roles_are_required_each_round(self):
        self.add(self.make(roles=("improve", "report"), points=(), module=""))
        wid = self.begin()["work_id"]
        self.assertIn("improve-result", self.check("unmet").stderr)
        self.collect(wid, self.role(wid, "improve-result"))
        self.assertEqual(self.check("unmet").returncode, 1)
        refused = self.check("unmet")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("improve-result", refused.stderr)
        self.collect(wid, self.role(wid, "improve-result"))
        self.assertEqual(self.check("unmet").returncode, 1)
        self.assertIn("improve-result", self.check("met").stderr)          # the result of the earlier round does not count
        self.collect(wid, self.role(wid, "improve-result"))
        self.assertEqual(self.check("met").returncode, 0)

    def test_the_report_is_required_before_every_completion(self):
        self.add(self.make(roles=("report",), points=(), module=""))
        wid = self.begin()["work_id"]
        self.assertEqual(self.check("met").returncode, 0)
        for args in (("step", "end", "work"), ("work", "finish", wid, "--outcome", "completed")):
            refused = self.cli(*args)
            self.assertNotEqual(refused.returncode, 0, refused.stdout)
            self.assertIn("finalize-work", refused.stderr)
        self.collect(wid, self.role(wid, "finalize-work"))
        self.ok("step", "end", "work")

    def test_a_plan_is_not_saved_without_the_planning_role(self):
        self.add(self.make(roles=("plan",), points=(), module=""))
        item = {"title": "t", "status": "ready", "acceptance": "a"}
        refused = self.cli("plan", "upsert", "--item", json.dumps(item))
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("planning method", refused.stderr)
        wid = self.ok("step", "begin", "talk")["work_id"]
        self.collect(wid, self.role(wid, "plan"))
        self.ok("plan", "upsert", "--item", json.dumps(item))


class RecoveryTest(Base):
    def test_cancelled_roles_do_not_count_and_status_shows_them(self):
        self.add(self.make(roles=("diagnose",), points=(), module=""))
        wid = self.ok("step", "begin", "talk", "--diagnose")["work_id"]
        ticket = self.role(wid, "diagnose-work")
        self.assertIn(ticket["dispatch_id"], self.cli("work", "status", wid).stdout)
        self.ok("step", "cancel", wid, ticket["dispatch_id"], "--reason", "host stopped")
        self.assertIn("diagnose-work", self.cli("step", "end", "talk").stderr)
        self.collect(wid, self.role(wid, "diagnose-work"))
        self.ok("step", "end", "talk")

    def test_one_side_is_kept_and_a_repeat_is_harmless(self):
        self.add(self.make(roles=("diagnose",), points=(), module=""))
        wid = self.begin()["work_id"]
        ticket = self.role(wid, "diagnose-work", 2)
        self.assertNotEqual(ticket["jobs"]["core"]["output_dir"], ticket["jobs"]["extension"]["output_dir"])
        kept = self.collect(wid, ticket, "--extension", "A", "--partial")
        self.assertEqual(kept["waiting"], ["comparison", "core"])
        changed = self.cli("step", "collect", wid, ticket["dispatch_id"], "--extension", "B", "--core", "C", "--comparison", "D")
        self.assertNotEqual(changed.returncode, 0)
        self.collect(wid, ticket, "--core", "C", "--comparison", "D")
        self.assertTrue(self.collect(wid, ticket, "--core", "C", "--comparison", "D")["already"])

    def test_a_changed_input_is_refused(self):
        source = self.root / "in.txt"
        source.write_text("1")
        wid = self.begin()["work_id"]
        ticket = self.ok("step", "role", wid, "plan", "--input", "in.txt")
        source.write_text("2")
        refused = self.cli("step", "collect", wid, ticket["dispatch_id"], "--core", "x")
        self.assertIn("input changed", refused.stderr)

    def test_code_is_not_started_again_without_saying_so(self):
        self.add(self.make(roles=("diagnose",), points=("role",), module=ROLE_CODE))
        wid = self.begin()["work_id"]
        ticket = self.role(wid, "diagnose-work", 1, "--use-code")
        self.ok("step", "cancel", wid, ticket["dispatch_id"], "--reason", "interrupted")
        args = ("step", "role", wid, "diagnose-work", "--input", "v1", "--option", "1", "--reason", "r", "--use-code")
        self.assertIn("--repeat-code", self.cli(*args).stderr)
        self.ok(*args, "--repeat-code")

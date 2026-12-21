import json

from tests.test_plugins import PluginCase


class RoleFlowTest(PluginCase):
    def test_core_only(self):
        wid = self.begin()["work_id"]
        args = ("step", "role", wid, "plan", "--input", "source")
        self.assertNotEqual(self.cli(*args, "--option", "1").returncode, 0)
        dispatch = self.ok(*args)
        self.assertEqual(list(dispatch["jobs"]), ["core"])
        self.ok("step", "collect", wid, dispatch["dispatch_id"], "--core", "plan and reasons")

    def test_skill_only_and_two_views(self):
        folder = self.make(roles=("diagnose",), points=())
        file = folder / "plugin.json"
        data = json.loads(file.read_text())
        del data["module"], data["code"]
        file.write_text(json.dumps(data))
        self.add(folder)
        wid = self.begin()["work_id"]
        args = ("step", "role", wid, "diagnose-work", "--input", "snapshot")
        for extra in [(), ("--option", "3"), ("--option", "2"), ("--option", "1", "--reason", "x", "--use-code")]:
            self.assertNotEqual(self.cli(*args, *extra).returncode, 0)
        dispatch = self.ok(*args, "--option", "2", "--reason", "conflicting evidence")
        self.assertTrue(dispatch["isolation_required"])
        self.assertEqual(dispatch["jobs"]["core"]["input"], "snapshot")
        self.assertNotIn("skill", dispatch["jobs"]["core"])
        self.assertIn("skill", dispatch["jobs"]["extension"])
        self.assertNotEqual(self.cli("step", "verify", "work", "--criteria", "met").returncode, 0)
        collect = ("step", "collect", wid, dispatch["dispatch_id"], "--extension", "method A")
        self.assertNotEqual(self.cli(*collect).returncode, 0)
        self.ok(*collect, "--core", "method B", "--comparison", "different causes")
        self.assertNotEqual(self.cli(*collect).returncode, 0)

    def test_optional_handler_and_fallback(self):
        folder = self.make(roles=("improve",), points=("role",), module="""
def register(registry):
    registry.add_stage_handler("role", lambda ctx, req: {"size": len(req["input"]), "role": req["role"]})
""")
        self.add(folder)
        wid = self.begin()["work_id"]
        args = ("step", "role", wid, "solve-problem", "--input", "abc", "--option", "1", "--reason", "known")
        for flags in [(), ("--use-code",)]:
            dispatch = self.ok(*args, *flags)
            self.assertEqual(list(dispatch["jobs"]), ["extension"])
            self.assertEqual(dispatch["jobs"]["extension"].get("code_result"),
                             {"size": 3, "role": "improve"} if flags else None)
            self.ok("step", "collect", wid, dispatch["dispatch_id"], "--extension", "evidence")

    def test_failure_is_reported_and_does_not_fall_back(self):
        wid = self.begin()["work_id"]
        self.add(self.make(roles=("plan",), points=("role",), module="""
def register(registry):
    registry.add_stage_handler("role", lambda ctx, request: {})
"""))
        failed = self.cli("step", "role", wid, "plan", "--option", "1", "--reason", "known",
                          "--input", "v1", "--use-code")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("role code failed", failed.stderr)

    def test_pending_role_prevents_closing_even_a_conversation(self):
        wid = self.ok("step", "begin", "talk")["work_id"]
        ticket = self.ok("step", "role", wid, "plan", "--input", "v1")
        self.assertNotEqual(self.cli("step", "end", "talk").returncode, 0)
        self.ok("step", "collect", wid, ticket["dispatch_id"], "--core", "checked v1")
        self.ok("step", "end", "talk")

    def test_instruction_and_diff_are_recorded(self):
        wid = self.begin()["work_id"]
        target = self.root / "tracked.txt"
        target.write_text("before\n", encoding="utf8")
        d = self.ok("step", "role", wid, "plan", "--input", "snapshot", "--trace-file", "tracked.txt")
        target.write_text("after\n", encoding="utf8")
        claim = json.dumps({"actor": "core", "instruction": "read source", "action": "revised", "evidence": "tracked.txt"})
        self.ok("step", "collect", wid, d["dispatch_id"], "--core", "done", "--applied-instruction", claim)
        events = list((self.root / "ops" / "work").rglob("events.jsonl"))
        all_events = [json.loads(line) for f in events for line in f.read_text(encoding="utf8").splitlines()]
        dispatch = next(e["role_dispatch"] for e in all_events if "role_dispatch" in e)
        result = next(e["role_result"] for e in all_events if "role_result" in e)
        self.assertIn("sha256", dispatch["skill_versions"]["core"])
        self.assertEqual(result["applied_instructions"][0]["action"], "revised")
        self.assertIn("+after", result["changes"][0]["diff"])
        self.assertNotEqual(result["changes"][0]["before_sha256"], result["changes"][0]["after_sha256"])

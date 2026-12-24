"""`step verify`: rounds and the next step come from the program, and a result-making work is completed only after a pass."""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from ops_core.ext.api import Cycle, Step
from ops_core.supervisor import completion, rounds, steps
from ops_core.work import record
from tests.helpers import TZ, TempRoot, make_plugin

SRC = Path(__file__).resolve().parents[1] / "src"
CHECKED = [{"criterion": "a", "verdict": "met", "evidence": "seen"}]


class CommandCase(TempRoot):
    def cli(self, *args, now="2026-11-30T09:00:00"):
        self.write_settings()
        return subprocess.run([sys.executable, "-m", "ops_core.cli", "--root", str(self.root), "--now", now + TZ, *args],
                              cwd=self.cwd, env={"PYTHONPATH": subprocess_pythonpath(str(SRC)), "PATH": "/usr/bin:/bin",
                                             **({"APPDATA": os.environ["APPDATA"]} if os.name == "nt" and "APPDATA" in os.environ else {})}, capture_output=True, text=True)

    def ok(self, *args, code=0, **kw):
        result = self.cli(*args, **kw)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def follow(self, work_id, *procedures):
        """Dispatch and collect the specialist role of each procedure."""
        for procedure in procedures:
            ticket = self.ok("step", "role", work_id, procedure, "--input", "v1", "--option", "1", "--reason", "r")
            self.ok("step", "collect", work_id, ticket["dispatch_id"], "--extension", "evidence")

    def begin(self, task="T-1"):
        item = json.dumps({"id": task, "title": "x", "status": "ready", "acceptance": ["a"], "target": "out"})
        if "planning method" in self.cli("plan", "upsert", "--item", item).stderr:     # a plugin plans its own way
            talk = self.ok("step", "begin", "talk")["work_id"]
            self.follow(talk, "plan")
            self.ok("plan", "upsert", "--item", item)      # saved while the work that planned it is open
            self.ok("step", "end", "talk")
        self.ok("plan", "upsert", "--item", item)
        begun = self.ok("step", "begin", "work", "--task", task)
        self.out = Path(begun["target"])
        (self.out / "report.md").write_text("one\n", encoding="utf-8")
        return begun

    def complete_item(self, task="T-1"):
        return self.cli("plan", "upsert", "--item", json.dumps({"id": task, "title": "x", "status": "completed", "acceptance": ["a"],
                                                               "leftovers": [], "verification": CHECKED}))

    def open_sessions(self):
        return json.loads(self.cli("step", "check").stdout)


class RoundsWithoutExtensionTest(CommandCase):
    def test_begin_names_round_1_and_the_first_step(self):
        begun = self.begin()
        self.assertEqual((begun["round"], begun["next"]["procedure"]), (1, "execute-task"))

    def test_a_conversation_has_no_rounds(self):
        begun = self.ok("step", "begin", "talk")
        self.assertNotIn("next", begun)
        self.assertEqual(self.cli("step", "verify", "talk", "--criteria", "met").returncode, 2)
        self.ok("step", "end", "talk")                      # and needs no pass

    def test_a_shortfall_is_improved_and_checked_again_then_it_can_be_completed(self):
        begun = self.begin()
        short = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        self.assertEqual((short["verdict"], short["round"], short["rounds_left"]), ("fail", 1, 2))
        self.assertEqual((short["next"]["round"], short["next"]["procedure"], short["next"]["then"]), (2, "improve-result", ["execute-task", "verify-result"]))
        again = self.ok("step", "begin", "work", "--task", "T-1")          # continued later: the program still knows
        self.assertEqual((again["round"], again["next"]), (2, short["next"]))
        passed = self.ok("step", "verify", "work", "--criteria", "met")
        self.assertEqual((passed["verdict"], passed["round"], passed["next"]["outcome"], passed["artifacts"]), ("pass", 2, "completed", 1))
        self.assertEqual(self.complete_item().returncode, 0)
        self.assertEqual(self.ok("step", "end", "work")["time"], "sealed")
        state = self.ok("work", "status", begun["work_id"])
        self.assertEqual((state["status"], state["last_verify"]["round"]), ("completed", 2))

    def test_a_missing_cause_is_refused_and_named(self):
        self.begin()
        refused = self.cli("step", "verify", "work", "--criteria", "unmet")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("--cause", refused.stderr)
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "unknown", code=1)["round"], 1)

    def test_an_unknown_cause_is_diagnosed_first(self):
        self.begin()
        short = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "unknown", code=1)
        self.assertEqual((short["next"]["procedure"], short["next"]["then"][0]), ("diagnose-work", "improve-result"))

    def test_three_failed_rounds_end_the_work_as_failed(self):
        self.begin()
        for number in (1, 2, 3):
            short = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
            self.assertEqual(short["round"], number)
        self.assertEqual((short["rounds_left"], short["next"]["procedure"], short["next"]["outcome"]), (0, "finalize-work", "failed"))
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "met", code=3)["verdict"], "fail")
        self.assertEqual(self.cli("step", "end", "work").returncode, 1)
        self.ok("step", "end", "work", "--outcome", "failed")
        refused = self.complete_item()
        self.assertEqual(refused.returncode, 1)
        self.assertIn("ended as failed", refused.stderr)
        self.assertEqual(self.open_sessions()["open_works"], [])


class MaxRoundsSettingTest(CommandCase):
    def setting(self, value):
        (self.root / "ops.json").write_text(json.dumps({"max_rounds": value}), encoding="utf-8")

    def fail(self):
        return self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)

    def test_the_setting_gives_more_rounds(self):
        self.setting(5)
        self.assertEqual(self.begin()["max_rounds"], 5)
        rows = [self.fail() for _ in range(5)]
        self.assertEqual([(row["round"], row["rounds_left"]) for row in rows], [(1, 4), (2, 3), (3, 2), (4, 1), (5, 0)])
        self.assertEqual((rows[3]["next"]["procedure"], rows[4]["next"]["outcome"]), ("improve-result", "failed"))
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "met", code=3)["verdict"], "fail")

    def test_a_started_work_keeps_its_limit(self):
        self.setting(2)
        self.begin()
        self.fail()
        self.setting(9)                      # raised in the middle of the work: it does not count
        again = self.ok("step", "begin", "work", "--task", "T-1")
        self.assertEqual((again["max_rounds"], again["round"]), (2, 2))
        self.assertEqual(self.fail()["rounds_left"], 0)

    def test_a_wrong_value_stops_the_command(self):
        for value in (0, -1, 2.5, "7", True, None):
            self.setting(value)
            result = self.cli("step", "begin", "talk")
            self.assertNotEqual(result.returncode, 0, value)
            self.assertIn("max_rounds", result.stderr + result.stdout)


class NoCompletionWithoutAPassTest(CommandCase):
    def test_every_way_to_a_completion_is_refused_and_nothing_is_closed(self):
        work_id = self.begin()["work_id"]
        for args in (("step", "end", "work"), ("work", "finish", work_id)):
            refused = self.cli(*args)
            self.assertEqual(refused.returncode, 1, args)
            self.assertIn("step verify work", refused.stderr)
        self.assertEqual(self.complete_item().returncode, 1)
        self.assertEqual(self.ok("work", "status", work_id)["status"], "running")
        self.ok("step", "verify", "work", "--criteria", "met")
        self.ok("step", "end", "work")

    def test_p02_a_refused_end_leaves_the_time_session_open(self):
        self.begin()
        before = self.open_sessions()
        self.assertEqual(self.cli("step", "end", "work").returncode, 1)
        after = self.open_sessions()
        for key, field in (("open_works", "work_id"), ("open_sessions", "step")):
            self.assertEqual([row[field] for row in after[key]], [row[field] for row in before[key]])

    def test_a_changed_or_missing_result_voids_the_pass(self):
        self.begin()
        self.ok("step", "verify", "work", "--criteria", "met")
        (self.out / "report.md").write_text("two\n", encoding="utf-8")
        refused = self.cli("step", "end", "work")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("out/report.md changed", refused.stderr)
        self.assertEqual(self.complete_item().returncode, 1)
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "met")["round"], 1)     # a pass never costs a round
        (self.out / "report.md").unlink()
        self.assertEqual(self.cli("step", "end", "work").returncode, 1)

    def test_failed_and_abandoned_need_no_pass(self):
        self.begin()
        self.ok("step", "end", "work", "--outcome", "abandoned")
        self.begin("T-2")
        self.ok("step", "end", "work", "--outcome", "failed")

    def test_named_artifacts_are_the_ones_that_count(self):
        self.begin()
        (self.root / "other.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.cli("step", "verify", "work", "--criteria", "met", "--artifact", "missing.txt").returncode, 2)
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "met", "--artifact", "other.txt")["artifacts"], 1)
        (self.out / "report.md").write_text("not judged\n", encoding="utf-8")
        self.ok("step", "end", "work")

    def test_an_output_folder_that_is_the_workspace_is_not_read(self):
        self.settings["project"] = {"target": "."}
        self.ok("step", "begin", "work")
        checked = self.ok("step", "verify", "work", "--criteria", "met")
        self.assertEqual(checked["artifacts"], 0)
        self.assertIn("--artifact", checked["messages"][0])
        self.ok("step", "end", "work")

    def test_a_report_written_by_end_does_not_hold_the_plan_item(self):
        self.begin()
        self.ok("step", "verify", "work", "--criteria", "met")
        self.ok("step", "end", "work", "--report", "out/report.md")          # Core itself adds the work_id line
        self.assertEqual(self.complete_item().returncode, 0)

    def test_verify_without_an_open_work_is_a_usage_error(self):
        self.assertEqual(self.cli("step", "verify", "work", "--criteria", "met").returncode, 2)

    def test_a_command_run_as_a_result_making_work_stays_open_until_it_is_checked(self):
        self.assertEqual(self.cli("work", "exec", "work", "--", sys.executable, "-c", "pass").returncode, 0)
        self.assertEqual(len(self.open_sessions()["open_works"]), 1)
        self.ok("step", "verify", "work", "--criteria", "met")
        self.assertEqual(self.cli("work", "exec", "talk", "--", sys.executable, "-c", "pass").returncode, 0)
        self.assertEqual(len(self.open_sessions()["open_works"]), 1)


class ExtensionCheckTest(TempRoot):
    """Handlers registered in this process; `AttachedExtensionTest` runs them through a real attached stack."""
    def setUp(self):
        super().setUp()
        self.reg = self.registry()
        self.answers, self.seen = [], []
        self.c = self.ctx()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(steps.begin(self.c, self.reg, "work"), 0)
        self.store = record.Store(self.c, self.reg)
        self.work_id = self.store.ids()[0]

    def add(self, point, handler, name="ext"):
        self.reg.registering = name
        self.reg.add_stage_handler(point, handler)
        self.reg.registering = None

    def scripted(self, *answers):
        left = list(answers)

        def check(ctx, request):
            self.seen.append(request)
            print("noise from the extension")
            answer = left.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        self.add("verify", check)

    def verify(self, criteria="met", **kw):
        if criteria == "unmet":
            kw.setdefault("cause", "clear")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = rounds.verify(self.c, self.reg, "work", criteria, **kw)
        return code, json.loads(out.getvalue())

    def test_both_checks_have_to_pass(self):
        self.scripted({"status": "fail", "score": 72, "instructions": "compare the figures"}, {"status": "pass", "score": 91})
        code, out = self.verify(cause="clear")
        self.assertEqual((code, out["verdict"], out["results"][0]["score"]), (1, "fail", 72))
        self.assertEqual((out["next"]["procedure"], out["next"]["then"]), ("improve-result", ["execute-task", "verify-result"]))
        self.assertIn("did not pass", completion.refusal(self.c, self.reg, self.store, self.work_id))
        self.assertEqual(self.verify()[1]["verdict"], "pass")
        self.assertIsNone(completion.refusal(self.c, self.reg, self.store, self.work_id))
        self.assertEqual([row["round"] for row in self.seen], [1, 2])
        self.assertEqual(self.seen[1]["previous"][0]["plugins"][0]["score"], 72)

    def test_the_extension_also_checks_an_unmet_round_and_its_pass_does_not_lift_it(self):
        self.scripted({"status": "pass", "score": 88}, {"status": "fail", "instructions": "fix"}, {"status": "need_agent", "message": "review"})
        for number in (1, 2, 3):
            code, out = self.verify("unmet")
            self.assertEqual((code, out["verdict"], out["round"]), (1, "fail", number))       # one fail a round, never two
        self.assertEqual([e["plugins"][0].get("score") for e in rounds.verdicts(self.store.read_events(self.work_id))], [88, None, None])

    def test_p12_a_delivered_review_passes_without_a_failed_round(self):
        self.scripted({"status": "need_agent", "message": "review", "result_file": "review.json"}, {"status": "pass"})
        self.assertEqual(self.verify()[1]["verdict"], "need_agent")
        (self.root / "review.json").write_text("{}", encoding="utf-8")
        code, out = self.verify()
        self.assertEqual((code, out["verdict"], out["rounds_left"]), (0, "pass", 3))

    def test_p17_unmet_rounds_and_extension_fails_share_the_limit(self):
        self.scripted({"status": "pass"}, {"status": "fail", "instructions": "x"}, {"status": "pass"})
        self.verify("unmet")
        self.verify()
        code, out = self.verify("unmet")
        self.assertEqual((code, out["rounds_left"], out["next"]["procedure"], out["next"]["outcome"]), (1, 0, "finalize-work", "failed"))
        self.assertIsNotNone(completion.refusal(self.c, self.reg, self.store, self.work_id))

    def test_p25_p26_an_unmet_round_counts_once_and_keeps_the_fix_instructions(self):
        self.scripted({"status": "fail", "instructions": "fix it"}, {"status": "need_agent"})
        first = self.verify("unmet")[1]
        self.assertEqual((first["rounds_left"], first["results"][0]["instructions"]), (2, "fix it"))
        second = self.verify("unmet")[1]
        self.assertEqual((second["verdict"], second["rounds_left"], second["next"]["procedure"]), ("fail", 1, "improve-result"))

    def test_improve_adds_its_instructions_only_after_its_own_fail(self):
        self.scripted({"status": "fail", "instructions": "A"}, {"status": "pass"})
        self.add("improve", lambda ctx, request, verdict: "B")
        self.assertEqual(self.verify()[1]["results"][0]["instructions"], "A\nB")
        self.assertNotIn("instructions", self.verify()[1]["results"][0])

    def test_fix_instructions_do_not_stand_for_a_known_cause(self):
        fail = {"status": "fail", "score": 60, "instructions": "compare the figures"}
        self.scripted(fail, dict(fail))
        found = self.verify()[1]["next"]                                       # the agent saw no shortfall: it cannot know the cause
        self.assertEqual((found["procedure"], found["then"]), ("diagnose-work", ["improve-result", "execute-task", "verify-result"]))
        self.assertEqual(self.verify("unmet", cause="unknown")[1]["next"]["procedure"], "diagnose-work")

    def test_an_unmet_result_without_a_cause_runs_no_check_and_costs_no_round(self):
        self.scripted({"status": "fail", "instructions": "fix"})
        with self.assertRaisesRegex(ValueError, "needs --cause"):
            self.verify("unmet", cause=None)
        self.assertEqual((self.seen, rounds.verdicts(self.store.read_events(self.work_id))), ([], []))
        code, out = self.verify("unmet", cause="clear")
        self.assertEqual((code, out["round"], out["rounds_left"], out["next"]["procedure"]), (1, 1, 2, "improve-result"))

    def test_a_fail_without_any_instruction_is_diagnosed_first(self):
        self.scripted({"status": "fail", "score": 60}, {"status": "fail", "score": 60})
        self.assertEqual(self.verify()[1]["next"]["procedure"], "diagnose-work")
        self.assertEqual(self.verify(cause="clear")[1]["next"]["procedure"], "improve-result")

    def test_need_agent_costs_no_round_but_must_bring_its_file(self):
        ask = {"status": "need_agent", "message": "review the pages", "result_file": "review.json"}
        self.scripted(ask, dict(ask), {"status": "need_agent", "result_file": "review.json"}, {"status": "pass"})
        code, out = self.verify()
        self.assertEqual((code, out["verdict"], out["rounds_left"], out["next"]["result_files"]), (1, "need_agent", 3, ["review.json"]))
        self.assertIsNotNone(completion.refusal(self.c, self.reg, self.store, self.work_id))
        self.assertEqual(self.verify()[1]["verdict"], "fail")                   # asked again, nothing was delivered
        (self.root / "review.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.verify()[1]["verdict"], "need_agent")
        self.assertEqual((self.verify()[1]["verdict"], rounds.fail_count(self.store.read_events(self.work_id))), ("pass", 1))

    def test_an_error_or_a_wrong_answer_is_a_fail_and_the_others_still_run(self):
        self.scripted(RuntimeError("boom"), {"status": "fine"}, {"status": "pass", "score": "high"})
        ran = []
        self.add("verify", lambda ctx, request: ran.append(1) or {"status": "pass"}, name="zz")
        for word in ("boom", "status", "score"):
            code, out = self.verify()
            self.assertEqual((code, [row["status"] for row in out["results"]]), (1, ["fail", "pass"]))
            self.assertIn(word, out["results"][0]["message"])
        self.assertEqual(len(ran), 3)

    def test_a_pass_is_void_when_the_extensions_changed(self):
        self.assertEqual(self.verify()[1]["verdict"], "pass")
        self.scripted({"status": "pass"})
        self.assertIn("plugins changed", completion.refusal(self.c, self.reg, self.store, self.work_id))
        self.verify()
        self.assertIsNone(completion.refusal(self.c, self.reg, self.store, self.work_id))

    def test_one_handler_for_each_point_and_only_known_points(self):
        self.add("verify", lambda ctx, request: None)
        with self.assertRaises(ValueError):
            self.add("verify", lambda ctx, request: None)
        with self.assertRaises(ValueError):
            self.add("end", lambda ctx, request: None)

    def test_a_nested_work_is_judged_with_its_parent(self):
        child, _ = record.start_work(self.store, "work", [], self.c.now, parent=self.work_id)
        self.assertIsNone(completion.refusal(self.c, self.reg, self.store, child))

    def test_a_step_an_extension_declares_as_autonomous_has_rounds_too(self):
        self.reg.add_cycle(Cycle("week", [Step("build", "autonomous")]))
        work_id, _ = record.start_work(self.store, "build", [], self.c.now)
        self.assertIn("step verify build", completion.refusal(self.c, self.reg, self.store, work_id))


class AddedPluginTest(CommandCase):
    MODULE = '''API_VERSION = 1


def register(registry):
    registry.add_stage_handler("verify", verify)
    registry.add_stage_handler("improve", improve)


def verify(ctx, request):
    text = open(ctx.root / request["artifacts"][0]["path"], encoding="utf-8").read()
    return {"status": "pass" if "total: 3" in text else "fail", "score": 90 if "total: 3" in text else 40}


def improve(ctx, request, verdict):
    return "let the writing skill add a total line"
'''

    def test_an_approved_plugin_judges_every_round(self):
        folder = make_plugin(self.root / "quality", "quality", self.MODULE, roles=("improve",), points=("verify", "improve"))
        sha = self.ok("plugin", "inspect", str(folder))["sha256"]
        self.ok("plugin", "add", str(folder), "--approve", sha)
        work_id = self.begin()["work_id"]
        self.follow(work_id, "improve-result")
        short = self.ok("step", "verify", "work", "--criteria", "met", code=1)
        self.assertEqual((short["results"][0]["plugin"], short["results"][0]["score"]), ("quality", 40))
        self.assertIn("total line", short["results"][0]["instructions"])
        self.assertTrue(Path(short["next"]["skills"]["improve-result"][0]["path"]).as_posix().endswith("improve-quality/SKILL.md"))
        self.assertEqual(self.cli("step", "end", "work").returncode, 1)
        (self.out / "report.md").write_text("total: 3\n", encoding="utf-8")
        self.follow(work_id, "improve-result")
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "met")["results"][0]["score"], 90)
        self.ok("step", "end", "work")


if __name__ == "__main__":
    unittest.main()
from tests.helpers import subprocess_pythonpath

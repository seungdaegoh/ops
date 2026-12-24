"""Roles: the program pairs a Core procedure with the extension skill that brings its method, and `--diagnose` starts with the cause."""
import json
import unittest

from tests.helpers import make_plugin
from tests.test_rounds import CommandCase

ALL = ("plan", "retry", "prepare", "diagnose", "solve", "improve", "report", "verify")


class RoleCase(CommandCase):
    def plugin(self, name, roles, add=0, steps=("*",), change=None):
        folder = make_plugin(self.root / name, name, roles=roles, **dict({"steps": steps}, **(change or {})))
        inspected = self.cli("plugin", "inspect", str(folder))
        sha = json.loads(inspected.stdout)["sha256"] if inspected.returncode == 0 else "0"
        result = self.cli("plugin", "add", str(folder), "--approve", sha)
        self.assertEqual(result.returncode, add, result.stderr)
        return result

    def solve(self, task="T-1", about=None, code=0):
        self.ok("plan", "upsert", "--item", json.dumps({"id": task, "title": "x", "status": "ready", "acceptance": ["gone"], "target": "out"}))
        return self.ok("step", "begin", "work", "--task", task, "--diagnose", *([about] if about else []), code=code)

    def names(self, following):
        return {key: ["%s:%s" % (row["plugin"], row["role"]) for row in rows] for key, rows in following.get("skills", {}).items()}


class WhichMethodTest(RoleCase):
    def test_a_solve_skill_takes_the_place_in_every_round(self):
        self.plugin("rep", ("diagnose", "solve", "improve"))
        begun = self.solve()
        wid = begun["work_id"]
        self.assertEqual((begun["next"]["procedure"], begun["next"]["then"]), ("diagnose-work", ["solve-problem", "execute-task", "verify-result"]))
        self.assertEqual(self.names(begun["next"]), {"diagnose-work": ["rep:diagnose"], "solve-problem": ["rep:solve"]})
        self.follow(wid, "diagnose-work", "solve-problem")
        again = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "unknown", code=1)["next"]      # it still shows: the cause was wrong
        self.assertEqual((again["procedure"], again["then"]), ("diagnose-work", ["solve-problem", "execute-task", "verify-result"]))
        self.follow(wid, "diagnose-work", "solve-problem")
        known = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)["next"]
        self.assertEqual((known["round"], known["procedure"], known["then"]), (3, "solve-problem", ["execute-task", "verify-result"]))
        self.assertEqual(self.names(known), {"solve-problem": ["rep:solve"]})
        resumed = self.ok("step", "begin", "work", "--task", "T-1")["next"]                    # the mark stays with the work
        self.assertEqual(resumed, known)

    def test_without_a_solve_skill_the_improve_skill_is_used_from_round_1(self):
        self.plugin("rep", ("improve",))
        self.assertEqual(self.names(self.solve()["next"]), {"solve-problem": ["rep:improve"]})

    def test_without_an_extension_the_order_is_the_same(self):
        following = self.solve()["next"]
        self.assertEqual(following, {"round": 1, "procedure": "diagnose-work", "then": ["solve-problem", "execute-task", "verify-result"]})

    def test_other_work_is_improved_not_solved(self):
        self.plugin("rep", ("solve", "improve", "diagnose"))
        begun = self.begin()
        self.assertEqual((begun["next"]["round"], begun["next"]["procedure"]), (1, "improve-result"))
        self.follow(begun["work_id"], "improve-result")
        short = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)["next"]
        self.assertEqual((short["procedure"], self.names(short)), ("improve-result", {"improve-result": ["rep:improve"]}))
        self.assertNotIn("read", short)
        self.follow(begun["work_id"], "improve-result")
        unclear = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "unknown", code=1)["next"]
        self.assertEqual(self.names(unclear), {"diagnose-work": ["rep:diagnose"], "improve-result": ["rep:improve"]})

    def test_p28_without_a_diagnose_role_core_finds_the_cause(self):
        self.plugin("rep", ("improve",))
        begun = self.begin()
        self.follow(begun["work_id"], "improve-result")
        short = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "unknown", code=1)["next"]
        self.assertEqual(short["procedure"], "diagnose-work")
        self.assertNotIn("diagnose-work", short.get("skills", {}))

    def test_the_program_names_the_skill_and_step_begin_hands_over_the_text(self):
        self.plugin("rep", ALL)
        for procedure in ("solve-problem", "plan", "finalize-work"):
            text = self.cli("skill", "internal", procedure).stdout
            self.assertIn("# Internal procedure: %s" % procedure, text)
            self.assertNotIn("METHOD", text)
        handed = self.begin()["plugins"][0]["skills"]
        self.assertEqual(sorted(row["role"] for row in handed), sorted(ALL))
        self.assertIn("METHOD improve of rep", [row["text"] for row in handed if row["role"] == "improve"][0])
        events = "".join(path.read_text(encoding="utf-8") for path in self.root.glob("ops/work/*/events.jsonl"))
        self.assertIn("plugin skills: rep/diagnose", events)


class RefusedRolesTest(RoleCase):
    def test_two_plugins_cannot_bring_the_same_method_for_one_step(self):
        self.plugin("one", ("solve", "improve"))
        self.assertIn("one and two both bring the role 'solve'", self.plugin("two", ("solve",), add=1).stderr)
        self.plugin("three", ("improve",))                              # two ways to improve can be followed together
        self.assertEqual(self.cli("plugin", "remove", "one").returncode, 0)
        self.plugin("two", ("solve",))

    def test_different_steps_may_each_have_their_own_method(self):
        self.plugin("one", ("diagnose",), steps=("work",))
        self.plugin("two", ("diagnose",), steps=("talk",))

    def test_a_wrong_declaration_is_refused(self):
        self.plugin("bad", ("solve",), add=1, change={"skills": {"cook": "skills/solve-bad"}})
        self.plugin("bad", ("solve",), add=1, change={"skills": {"solve": "skills"}})
        self.plugin("bad", ("solve",), add=1, change={"steps": []})

    def test_a_changed_role_skill_stops_the_work_and_is_not_replaced(self):
        self.plugin("rep", ("solve", "improve"))
        begun_work = self.begin()
        self.follow(begun_work["work_id"], "improve-result")
        path = self.root / "rep/skills/solve-rep/SKILL.md"
        approved = path.read_text(encoding="utf-8")
        path.write_text(approved + "x", encoding="utf-8")
        refused = self.cli("step", "verify", "work", "--criteria", "unmet")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("changed since they were approved", refused.stdout)
        begun = self.cli("step", "begin", "work", "--task", "T-1", "--diagnose")
        self.assertEqual(begun.returncode, 1)
        self.assertNotIn("METHOD", begun.stdout)
        self.ok("step", "begin", "talk")                               # talking stays possible: that is where it is settled
        sha = self.ok("plugin", "inspect", str(self.root / "rep"))["sha256"]
        self.ok("plugin", "add", str(self.root / "rep"), "--approve", sha)
        self.assertEqual(self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "unknown", code=1)["round"], 1)     # nothing was counted


class DiagnoseTest(RoleCase):
    def failed(self):
        work_id = self.begin()["work_id"]
        self.ok("step", "end", "work", "--outcome", "failed")
        return work_id

    def test_asking_why_continues_the_conversation_and_needs_no_round(self):
        self.plugin("rep", ("diagnose", "solve"))
        work_id = self.failed()
        first = self.ok("step", "begin", "talk")
        self.assertNotIn("next", first)
        asked = self.ok("step", "begin", "talk", "--diagnose", work_id)
        self.assertEqual((asked["work_id"], asked["reused"]), (first["work_id"], True))
        self.assertEqual((asked["next"]["procedure"], asked["next"]["then"], asked["next"]["about"]), ("diagnose-work", ["answer"], work_id))
        self.assertEqual(self.names(asked["next"]), {"diagnose-work": ["rep:diagnose"]})
        self.assertEqual([row["role"] for row in asked["plugins"][0]["skills"]], ["diagnose"])
        self.assertNotIn("round", asked)
        self.follow(asked["work_id"], "diagnose-work")
        self.ok("step", "end", "talk")

    def test_an_unknown_work_or_another_step_starts_nothing(self):
        self.assertEqual(self.cli("step", "begin", "talk", "--diagnose", "W-20260101-000000-0000").returncode, 1)
        work_id = self.failed()
        self.settings["user_time"] = {"autonomous": ["build"]}
        refused = self.cli("step", "begin", "build", "--diagnose", work_id)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("step begin work --diagnose %s" % work_id, refused.stderr)
        self.assertEqual(self.open_sessions()["open_works"], [])

    def test_a_solved_problem_needs_a_pass_like_any_work(self):
        work_id = self.failed()
        begun = self.solve(about=work_id)
        self.assertEqual(self.cli("step", "end", "work").returncode, 1)
        self.ok("step", "verify", "work", "--criteria", "met")
        self.ok("step", "end", "work")
        self.assertEqual(self.ok("work", "status", begun["work_id"])["diagnoses"], {"work_id": work_id})

    def test_a_work_with_checked_rounds_is_not_turned_into_another_kind(self):
        self.begin()
        self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        again = self.ok("step", "begin", "work", "--task", "T-1", "--diagnose")
        self.assertEqual(again["next"]["procedure"], "improve-result")
        self.assertIn("without --diagnose", again["messages"][-1])


if __name__ == "__main__":
    unittest.main()

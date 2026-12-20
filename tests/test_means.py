import json
import tempfile
import time
import unittest
from pathlib import Path

from ops_core.supervisor import rounds
from ops_core.supervisor.means import files_of, restore, snapshot
from tests.helpers import make_plugin
from tests.test_roles import RoleCase
from tests.test_rounds import CommandCase


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.work = self.root / "state" / "work"

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_snapshots_preserve_each_version(self):
        source = self.write("method.txt", "first")
        first = snapshot(self.root, self.work, ["method.txt"], 1)
        source.write_text("second", encoding="utf-8")
        second = snapshot(self.root, self.work, ["method.txt"], 2)
        self.assertNotEqual(first["sha256"], second["sha256"])
        self.assertEqual((self.work / first["snapshot"] / "files" / "method.txt").read_text(), "first")

    def test_missing_means_rejected(self):
        with self.assertRaises(ValueError):
            snapshot(self.root, self.work, ["missing"], 1)

    def test_outside_the_workspace_and_protected_folders_are_refused(self):
        self.write("ext/skills/improve/SKILL.md", "e")
        for names, excluded in ((["../x"], ()), (["ext/skills/improve/SKILL.md"], [self.root / "ext/skills/improve"]),
                                (["ext"], [self.root / "ext/skills/improve"])):
            with self.assertRaises(ValueError):
                files_of(self.root, names, excluded)

    def test_restore_puts_a_folder_back_and_keeps_what_it_replaces(self):
        self.write("tool/a.py", "one")
        kept = snapshot(self.root, self.work, ["tool"], 1)
        self.write("tool/a.py", "two")
        self.write("tool/extra.py", "new")
        done = restore(self.root, self.work, kept, ["tool"])
        self.assertEqual((done["restored"], done["removed"]), (["tool/a.py"], ["tool/extra.py"]))
        self.assertEqual((self.root / "tool/a.py").read_text(), "one")
        self.assertEqual((self.work / done["backup"] / "files/tool/extra.py").read_text(), "new")

    def test_a_damaged_copy_restores_nothing(self):
        self.write("m.txt", "one")
        kept = snapshot(self.root, self.work, ["m.txt"], 1)
        (self.work / kept["snapshot"] / "files/m.txt").write_text("x", encoding="utf-8")
        self.write("m.txt", "two")
        with self.assertRaises(ValueError):
            restore(self.root, self.work, kept, ["m.txt"])
        self.assertEqual((self.root / "m.txt").read_text(), "two")


class MeansCommandTest(RoleCase):
    def start(self, *means):
        self.ok("plan", "upsert", "--item", json.dumps({"id": "T-1", "title": "x", "status": "ready", "acceptance": ["a"], "target": "out"}))
        args = [part for name in means for part in ("--means", name)]
        begun = self.ok("step", "begin", "work", "--task", "T-1", *args)
        self.out = Path(begun["target"])
        (self.out / "report.md").write_text("one\n", encoding="utf-8")
        return begun

    def test_p20_the_skill_of_an_extension_is_refused_and_a_copy_is_not(self):
        self.plugin("rep", ("improve",))
        self.ok("plan", "upsert", "--item", json.dumps({"id": "T-1", "title": "x", "status": "ready", "acceptance": ["a"]}))
        refused = self.cli("step", "begin", "work", "--task", "T-1", "--means", "rep/skills/improve-rep/SKILL.md")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("use a copy", refused.stderr)
        self.assertEqual(self.open_sessions()["open_works"], [])
        (self.root / "copy.md").write_text("x", encoding="utf-8")
        self.ok("step", "begin", "work", "--task", "T-1", "--means", "copy.md")

    def test_p23_three_failed_rounds_on_a_copy_leave_the_original(self):
        (self.root / "SKILL.md").write_text("original\n", encoding="utf-8")
        (self.root / "copy.md").write_text("original\n", encoding="utf-8")
        self.start("copy.md")
        for number in (1, 2, 3):
            (self.root / "copy.md").write_text("try %d\n" % number, encoding="utf-8")
            last = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        self.assertEqual((last["next"]["outcome"], (self.root / "SKILL.md").read_text(encoding="utf-8")), ("failed", "original\n"))

    def test_p21_an_unchanged_means_is_recorded_and_said(self):
        (self.root / "writer.md").write_text("how\n", encoding="utf-8")
        self.start("writer.md")
        first = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        self.assertIsNone(first["means_changed"])
        second = self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        self.assertIs(second["means_changed"], False)
        self.assertIn("did not change", second["messages"][-1])
        (self.root / "writer.md").write_text("better\n", encoding="utf-8")
        third = self.ok("step", "verify", "work", "--criteria", "met")
        self.assertIs(third["means_changed"], True)

    def test_the_declared_means_stay_after_a_checked_round(self):
        for name in ("a.md", "b.md"):
            (self.root / name).write_text(name, encoding="utf-8")
        self.start("a.md")
        self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        again = self.ok("step", "begin", "work", "--task", "T-1", "--means", "b.md")
        self.assertIn("means stay", again["messages"][-1])

    def test_restore_by_round_and_a_missing_score_is_said(self):
        (self.root / "writer.md").write_text("first\n", encoding="utf-8")
        work_id = self.start("writer.md")["work_id"]
        self.ok("step", "verify", "work", "--criteria", "unmet", "--cause", "clear", code=1)
        (self.root / "writer.md").write_text("second\n", encoding="utf-8")
        self.assertIn("--round", self.cli("step", "restore-means", "work").stderr)
        done = self.ok("step", "restore-means", "work", "--work-id", work_id, "--round", "1")
        self.assertEqual((done["round"], done["restored"]), (1, ["writer.md"]))
        self.assertEqual((self.root / "writer.md").read_text(encoding="utf-8"), "first\n")


class ScoreAndTimeoutTest(CommandCase):
    def test_the_best_scored_round_is_chosen(self):
        def event(number, verdict, score):
            return {"event_type": "verify", "round": number, "verdict": verdict, "means": {"x": 1},
                    "plugins": [] if score is None else [{"score": score}]}
        events = [event(1, "fail", 40), event(2, "fail", 80), event(3, "fail", 60)]
        self.assertEqual(rounds.best_round(events)["round"], 2)
        self.assertEqual(rounds.best_round(events + [event(3, "pass", 70)])["verdict"], "pass")
        self.assertIsNone(rounds.best_round([event(1, "fail", None)]))

    def test_a_check_that_never_ends_is_a_fail_and_the_command_ends(self):
        folder = make_plugin(self.root / "slow", "slow",
                             "def register(registry):\n    registry.add_stage_handler('verify', verify)\n\n\n"
                             "def verify(ctx, request):\n    import time\n    while True:\n        print('busy')\n        time.sleep(0.05)\n",
                             points=("verify",))
        sha = self.ok("plugin", "inspect", str(folder))["sha256"]
        self.ok("plugin", "add", str(folder), "--approve", sha)
        self.settings["check_timeout_seconds"] = 1
        self.begin()
        started = time.monotonic()
        short = self.ok("step", "verify", "work", "--criteria", "met", code=1)
        self.assertLess(time.monotonic() - started, 20)
        self.assertIn("did not finish within 1 seconds", short["results"][0]["message"])


del CommandCase, RoleCase


if __name__ == "__main__":
    unittest.main()

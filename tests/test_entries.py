"""Words and commands a plugin declares: the program starts that plugin's step; without one, `talk` starts as before."""
import unittest

from tests.helpers import make_plugin
from tests.test_plugins import PluginCase

MODULE = """from ops_core.ext.api import Cycle, Step

def register(registry):
    registry.add_cycle(Cycle(%r, [Step(%r, "attended"), Step(%r, "autonomous")]))
"""


class EntriesCase(PluginCase):
    def kit(self, name="demo-kit", prefix="demo", **more):
        think, run = prefix + "-think", prefix + "-run"
        data = {"entries": [{"words": ["think"], "step": think, "modes": {"long": ["long", "deep"]}},
                            {"words": ["run"], "step": run}], "commands": [think]}
        data.update(more)
        return make_plugin(self.root / name, name, module=MODULE % (name, think, run), steps=(think, run), **data)

    def library(self, *names):
        for name in names:
            folder = self.root / "library" / "skills" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "SKILL.md").write_text("---\nname: %s\ndescription: d\n---\ntext\n" % name, encoding="utf-8")
        self.ok("stack", "attach", str(self.root / "library"))

    def begin(self, request):
        out = self.ok("step", "begin", "talk", "--request", request)
        if out["started"]:
            self.ok("step", "end", out["step"], "--outcome", "abandoned")
        return out

    def command(self, name, tool=".claude"):
        return self.root / tool / "skills" / name / "SKILL.md"


class EntriesTest(EntriesCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)

    def test_a_step_begun_by_its_name_records_the_same_skill(self):
        self.library("demo-think", "demo-run")
        self.add(self.kit())
        for step in ("demo-think", "demo-run"):
            work = self.ok("step", "begin", step)["work_id"]
            rows = self.ok("trace", "show", work)["works"][0]["instructions"]
            self.assertIn((step, "demo-kit"), [(row["name"], row["from"]) for row in rows])
            self.ok("step", "end", step, "--outcome", "abandoned")

    def test_a_declared_word_starts_that_step_only_when_it_is_the_request(self):
        self.assertEqual(self.begin("think")["step"], "talk")       # nothing declares it yet
        self.library("demo-think", "demo-run")
        self.add(self.kit())
        for said, step in (("think", "demo-think"), ("  THINK  ", "demo-think"), ("/think", "demo-think"), ("run", "demo-run")):
            self.assertEqual(self.begin(said)["step"], step, said)
        long = self.begin("think deep about the login")["entry"]
        self.assertEqual((long["mode"], long["rest"], long["skill"]["name"]), ("long", "about the login", "demo-think"))
        for said in ("think about it", "run the tests"):
            out = self.begin(said)
            self.assertEqual((out["started"], out["entry"]["kind"]), (False, "candidate"), said)
            self.nothing_open()
        self.assertIn('--request "think"', self.begin("think please")["next"])
        for said in ("/talk think", "talk think", "/talk /demo-think long"):
            self.assertEqual(self.begin(said)["step"], "demo-think", said)
        self.assertEqual(self.begin("/talk think please")["entry"]["kind"], "candidate")
        self.assertNotIn("entry", self.begin("make me a report"))
        typed = self.begin("/demo-think long")
        self.assertEqual((typed["step"], typed["entry"]["mode"]), ("demo-think", "long"))
        self.assertEqual(self.begin("demo-think")["step"], "talk")      # not typed as a command
        self.assertIn("demo-think (demo-kit)", self.cli("checkup").stdout)
        self.assertEqual(self.ok("status")["plugins"][0]["commands"], ["demo-think"])
        self.ok("plugin", "remove", "demo-kit")
        self.assertEqual(self.begin("think")["step"], "talk")

    def test_two_plugins_wait_for_the_users_choice_and_broken_or_missing_do_not_start(self):
        self.library("demo-think", "demo-run")
        first = self.kit()
        self.add(first)
        self.add(self.kit("other-kit", "other", commands=[]))
        out = self.begin("think")
        self.assertEqual((out["step"], out["entry"]["kind"], out["entry"]["plugins"]), ("talk", "conflict", ["demo-kit", "other-kit"]))
        self.ok("plugin", "remove", "other-kit")
        self.change(self.code_file(first))
        refused = self.cli("step", "begin", "talk", "--request", "think")
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("broken", refused.stderr)

    def test_a_missing_skill_does_not_start_and_reserved_words_are_refused(self):
        self.add(self.kit())
        refused = self.cli("step", "begin", "talk", "--request", "think")
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("not attached", refused.stderr)
        bad = self.kit("bad-kit", "bad", entries=[{"words": ["approve"], "step": "bad-think"}])
        self.assertNotEqual(self.cli("plugin", "inspect", str(bad)).returncode, 0)

    def test_declared_commands_follow_the_skill_and_the_users_choice(self):
        folder = self.kit()
        self.add(folder)
        self.assertFalse(self.command("demo-think").exists())       # its skill is not attached yet
        self.library("demo-think", "demo-run")
        self.assertIn("run.py --root .", self.command("demo-think").read_text(encoding="utf-8"))
        self.ok("skill", "command", "remove", "demo-think")
        self.add(folder)
        self.assertFalse(self.command("demo-think").exists())       # the user's removal is kept
        self.ok("skill", "command", "add", "demo-think")
        self.ok("plugin", "remove", "demo-kit")
        self.assertTrue(self.command("demo-think").exists())        # the user's own request stays
        self.assertTrue(self.command("talk").exists())

    def test_a_folder_that_cannot_be_written_is_reported_and_the_rest_is_made(self):
        self.add(self.kit())
        (self.root / ".agents" / "skills" / "demo-think").write_text("in the way", encoding="utf-8")
        for name in ("demo-think", "demo-run"):
            folder = self.root / "library" / "skills" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "SKILL.md").write_text("---\nname: %s\ndescription: d\n---\ntext\n" % name, encoding="utf-8")
        made = self.ok("stack", "attach", str(self.root / "library"))["declared_commands"]
        self.assertEqual(len(made["not_written"]), 1)
        self.assertIn("skill command add demo-think", made["tell_user"])
        self.assertTrue(self.command("demo-think").exists())

    def test_removing_the_plugin_removes_only_what_it_declared(self):
        self.library("demo-think", "demo-run")
        mine = self.command("demo-think", ".agents")
        mine.parent.mkdir(parents=True)
        mine.write_text("my own\n", encoding="utf-8")
        self.add(self.kit())
        self.assertTrue(self.command("demo-think").exists())
        self.ok("plugin", "remove", "demo-kit")
        self.assertFalse(self.command("demo-think").exists())
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own\n")


if __name__ == "__main__":
    unittest.main()

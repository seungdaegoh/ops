from tests.helpers import subprocess_pythonpath
"""Left-over work must be recorded, and work the user has not cleared must not run."""
import json
import os
import subprocess
import sys
from pathlib import Path

from tests.helpers import TZ, TempRoot

SRC = Path(__file__).resolve().parents[1] / "src"
CHECKED = [{"criterion": "a", "verdict": "met", "evidence": "seen"}]     # what completing a run item also needs


class CliCase(TempRoot):
    def cli(self, *args, now="2026-11-30T09:00:00"):
        self.write_settings()
        env = {"PYTHONPATH": subprocess_pythonpath(str(SRC)), "PATH": "/usr/bin:/bin"}
        return subprocess.run([sys.executable, "-m", "ops_core.cli", "--root", str(self.root), "--now", now + TZ, *args],
                              cwd=self.cwd, env=env, capture_output=True, text=True)

    def upsert(self, **item):
        item.setdefault("title", item["id"])
        return self.cli("plan", "upsert", "--item", json.dumps(item))

    def saved(self, **item):
        result = self.upsert(**item)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def works(self):
        return self.cli("work", "list").stdout.strip()


class NotClearedItemsDoNotRunTest(CliCase):
    def test_an_autonomous_step_refuses_a_planned_or_cancelled_item_and_starts_nothing(self):
        self.saved(id="T-planned", status="planned", open_questions=["criteria?"])
        self.saved(id="T-cancelled", status="cancelled")
        self.saved(id="T-ready", status="ready", acceptance=["a"])
        for task in ("T-planned", "T-cancelled"):
            result = self.cli("step", "begin", "work", "--task", task)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(task, result.stderr)
        mixed = self.cli("step", "begin", "work", "--task", "T-ready", "--task", "T-planned")
        self.assertEqual(mixed.returncode, 1)
        self.assertEqual(self.works(), "")
        self.assertEqual(self.cli("step", "check").returncode, 0)
        self.assertEqual(self.cli("step", "begin", "work", "--task", "T-ready").returncode, 0)

    def test_talking_about_a_planned_item_is_still_allowed(self):
        self.saved(id="T-planned", status="planned", open_questions=["criteria?"])
        self.assertEqual(self.cli("step", "begin", "talk", "--task", "T-planned").returncode, 0)


class LeftOverWorkIsDeclaredTest(CliCase):
    def run_item(self):
        self.saved(id="T-1", status="ready", acceptance=["a"])
        self.assertEqual(self.cli("step", "begin", "work", "--task", "T-1").returncode, 0)
        self.assertEqual(self.cli("step", "verify", "work", "--criteria", "met").returncode, 0)

    def test_completing_an_item_that_was_run_requires_saying_what_is_left(self):
        self.run_item()
        refused = self.upsert(id="T-1", status="completed", acceptance=["a"])
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("leftovers", refused.stderr + refused.stdout)
        self.saved(id="T-1", status="completed", acceptance=["a"], leftovers=[], verification=CHECKED)

    def test_the_named_leftovers_must_be_other_items_of_the_plan(self):
        self.run_item()
        for wrong in (["T-9"], ["T-1"], "none"):
            self.assertNotEqual(self.upsert(id="T-1", status="completed", acceptance=["a"], leftovers=wrong).returncode, 0, wrong)
        self.saved(id="T-2", status="planned", open_questions=["criteria?"])
        self.saved(id="T-1", status="completed", acceptance=["a"], leftovers=["T-2"], verification=CHECKED)
        self.saved(id="T-1", status="completed", acceptance=["a"])          # saved again: the declaration is kept
        items = {i["id"]: i for i in json.loads(self.cli("plan", "show").stdout)["items"]}
        self.assertEqual(items["T-1"]["leftovers"], ["T-2"])

    def test_a_reopened_item_declares_again(self):
        self.run_item()
        self.saved(id="T-1", status="completed", acceptance=["a"], leftovers=[], verification=CHECKED)
        self.saved(id="T-1", status="in_progress", acceptance=["a"])
        self.assertNotEqual(self.upsert(id="T-1", status="completed", acceptance=["a"]).returncode, 0)

    def test_a_finished_item_taken_over_from_a_list_needs_the_same_declaration_and_evidence(self):
        refused = self.upsert(id="OLD-1", status="completed", acceptance=["was done"])
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("requires leftovers", refused.stderr)
        self.saved(id="OLD-1", status="completed", acceptance=["was done"], leftovers=[],
                   verification=[{"criterion": "was done", "verdict": "met", "evidence": "the list says so"}])

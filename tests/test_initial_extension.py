from types import SimpleNamespace
from unittest.mock import patch

from tests.test_plugins import PluginCase
from ops_core.supervisor import rounds, skills


def test_first_attempt_uses_applicable_improve_role():
    plugin = {"name": "test", "steps": ["work"], "skills": {"improve": {"name": "improve", "path": "unused"}}}
    registry = SimpleNamespace(plugins=[plugin])
    with patch.object(skills, "_usable", return_value={"plugin": "test", "role": "improve", "path": "unused"}):
        assert rounds.next_step([], registry, "work")["procedure"] == "improve-result"
        assert rounds.next_step([], registry, "other")["procedure"] == "execute-task"
        assert rounds.next_step([], SimpleNamespace(plugins=[]), "work")["procedure"] == "execute-task"


def test_solve_starts_with_diagnosis():
    with patch.object(rounds, "problem_of", return_value={"work_id": "x"}):
        assert rounds.next_step([], SimpleNamespace(plugins=[]), "work")["procedure"] == "diagnose-work"


class FirstRoundTest(PluginCase):
    def test_first_round_requires_a_decision_and_complete_collection(self):
        self.add(self.make(roles=("improve",), points=(), module=""))
        begun = self.begin()
        wid = begun["work_id"]
        self.assertEqual(begun["next"]["procedure"], "improve-result")
        self.assertEqual(begun["next"]["then"], ["execute-task", "verify-result"])
        self.assertEqual(begun["next"]["skills"]["improve-result"][0]["plugin"], "check")
        verify = ("step", "verify", "work", "--criteria", "met")
        self.assertIn("improve-result", self.cli(*verify).stderr)
        dispatch = ("step", "role", wid, "improve-result", "--input", "original")
        for flags in [(), ("--option", "1"), ("--option", "3", "--reason", "invalid")]:
            self.assertNotEqual(self.cli(*dispatch, *flags).returncode, 0)
        ticket = self.ok(*dispatch, "--option", "2", "--reason", "two plausible causes")
        self.assertTrue(ticket["isolation_required"])
        collect = ("step", "collect", wid, ticket["dispatch_id"])
        self.ok(*collect, "--extension", "measure unchanged", "--partial")
        self.assertIn("step collect", self.cli(*verify).stderr)
        self.ok(*collect, "--core", "measure unchanged", "--comparison", "agree")
        self.assertEqual(self.ok(*verify)["round"], 1)

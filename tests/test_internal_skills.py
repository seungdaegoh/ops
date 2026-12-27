"""The entry skill's intent table, the internal skill headers, and `skill internal`."""
import unittest
import tempfile
import json
import re
import subprocess
import sys
from pathlib import Path


from ops_core.supervisor.skills import core_skill_root, internal_skill_names, read_internal_skill
from ops_core.supervisor.workflow import _RETRY_TARGETS, _ROUTES

SRC = Path(__file__).resolve().parents[1] / "src"
HEADER = ("## Input", "## Records to read", "## Records to write", "## Commands", "## Ask the user when", "## Methods of plugins")


def cli(tmp_path, *args):
    (tmp_path / "ws").mkdir(exist_ok=True)
    return subprocess.run([sys.executable, "-m", "ops_core.cli", "--root", str(tmp_path / "ws"), *args],
                          env={"PYTHONPATH": subprocess_pythonpath(str(SRC)), "PATH": "/usr/bin:/bin", "OPS_STATE_DIR": str(tmp_path / "state")},
                          capture_output=True, text=True)


def intent_table():
    """{intent: (internal skill names in order)} read from the table in the talk SKILL.md."""
    text = (core_skill_root() / "talk" / "SKILL.md").read_text(encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 2 and cells[0].startswith("`"):
            rows[cells[0].strip("`")] = tuple(re.findall(r"`([a-z-]+)`", cells[1]))
    return rows


class InternalSkillsTest(unittest.TestCase):
    def fresh(self):
        """A new temporary folder (and, for stack tests, a workspace that has run setup)."""
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        tmp_path = Path(holder.name)
        return tmp_path

    def test_the_intent_table_in_the_entry_skill_is_the_routing_in_code(self):
        table = intent_table()
        for intent, skills in _ROUTES.items():
            assert table.get(intent) == skills, "intent %s: SKILL.md has %s, code has %s" % (intent, table.get(intent), skills)
        assert "retry" in table
        assert set(table) == set(_ROUTES) | {"retry"}

    def test_the_retry_row_names_every_retry_target(self):
        text = (core_skill_root() / "talk" / "SKILL.md").read_text(encoding="utf-8")
        for target in _RETRY_TARGETS:
            assert "`%s`" % target in text

    def test_every_internal_skill_has_the_common_header(self):
        for name in internal_skill_names():
            with self.subTest(name=name):
                text = read_internal_skill(name)
                positions = [text.find(section) for section in HEADER]
                assert all(pos >= 0 for pos in positions), "%s lacks %s" % (name, [h for h, p in zip(HEADER, positions) if p < 0])
                assert positions == sorted(positions), "%s: header sections are out of order" % name

    def test_skill_internal_lists_and_reads_without_a_tool_pointer(self):
        tmp_path = self.fresh()
        listed = json.loads(cli(tmp_path, "skill", "internal").stdout)["internal_skills"]
        assert [item["name"] for item in listed] == internal_skill_names()
        assert all(item["summary"] for item in listed)
        shown = cli(tmp_path, "skill", "internal", "retry-workflow")
        assert shown.returncode == 0 and "retry" in shown.stdout.lower()
        assert shown.stdout == read_internal_skill("retry-workflow")
        assert cli(tmp_path, "skill", "internal", "nope").returncode == 1
        assert cli(tmp_path, "skill", "internal", "../talk").returncode == 1
        names = [item["name"] for item in json.loads(cli(tmp_path, "skill", "list").stdout)["skills"]]
        assert "run" not in names and "retry-workflow" not in names


class SkillTextTest(unittest.TestCase):
    """Rules a real agent missed in the first trial (2026-12-10), and the tracked copy of the packaged skills."""

    def text(self, relative):
        return " ".join((core_skill_root() / relative / "SKILL.md").read_text(encoding="utf-8").split())

    def test_the_tracked_state_folder_copy_equals_the_packaged_skills(self):
        copy = SRC.parent / "skills"
        for source in sorted(core_skill_root().rglob("SKILL.md")):
            relative = source.relative_to(core_skill_root())
            if (copy / relative).is_file():
                with self.subTest(skill=str(relative)):
                    assert (copy / relative).read_bytes() == source.read_bytes(), "setup would overwrite the edited copy"

    def test_the_talk_step_is_closed_before_an_autonomous_step(self):
        for relative in ("talk", "internal/execute-task"):
            assert "before you start an autonomous step" in self.text(relative), relative

    def test_the_entry_skill_itself_states_the_rules_a_smaller_model_skipped(self):
        entry = self.text("talk")
        assert "read every internal skill in its row" in entry
        assert "A title is not a completion criterion" in entry

    def test_a_run_is_closed_in_order_with_left_over_work_defined_and_a_fixed_report(self):
        wrap = self.text("internal/finalize-work")
        for words in ("Read this procedure again after the work", "leftovers", "was not done or is not covered by the acceptance",
                      "Criteria", "Done", "Not done", "Evidence", "one question: whether to do each of them"):
            assert words in wrap, words
        assert wrap.index("save each leftover") < wrap.index("`plan upsert` the item") < wrap.index("write the report")

    def test_left_over_work_is_recorded_without_asking_and_run_only_when_cleared(self):
        run, wrap, plan = self.text("internal/execute-task"), self.text("internal/finalize-work"), self.text("internal/plan")
        assert "Recording a leftover needs no approval; running it does" in wrap
        assert "`planned` or `cancelled`" in run
        assert "`cancelled`" in plan

    def test_approved_work_goes_on_without_asking_within_the_limits(self):
        wrap, order, talk = self.text("internal/finalize-work"), self.text("internal/orchestrate"), self.text("talk")
        assert "an approval the user already gave is enough" in wrap
        assert "Not covered: record it and go on with the rest" in wrap
        assert "report once for the whole request" in wrap
        assert "take the next one without asking" in order and "`ledger gate" in order
        assert "go on with the remaining work item after item without asking" in talk
        assert "never ask the user to change a limit" in order

    def test_the_first_plan_holds_every_item_of_the_source_list(self):
        assert "save every item it holds" in self.text("internal/plan")

    def test_an_answer_is_saved_as_the_whole_sentence(self):
        for relative in ("talk", "internal/plan", "internal/request-intake", "internal/finalize-work"):
            assert "the whole sentence, endings included" in self.text(relative), relative

    def test_a_title_is_not_a_completion_criterion_and_the_users_words_are_kept(self):
        for relative in ("internal/request-intake", "internal/plan"):
            assert "A title is not a completion criterion" in self.text(relative), relative
            assert "in the user's own words" in self.text(relative), relative


if __name__ == "__main__":
    unittest.main()


class RenamedProceduresTest(unittest.TestCase):
    """Internal procedures renamed in the target design: 15 names, no old name left after a setup update."""

    OLD = ("run", "wrap-up-run", "diagnose-run", "attach-stack")

    def test_fifteen_internal_procedures_without_the_old_names(self):
        names = internal_skill_names()
        assert len(names) == 14
        assert not set(self.OLD) & set(names)
        for name in ("orchestrate", "execute-task", "verify-result", "improve-result", "finalize-work", "diagnose-work", "manage-stack"):
            assert name in names

    def test_every_name_in_the_routes_is_an_internal_procedure(self):
        known = set(internal_skill_names())
        for names in list(_ROUTES.values()) + list(_RETRY_TARGETS.values()):
            assert set(names) <= known

    def test_no_internal_text_points_to_an_old_name(self):
        for name in internal_skill_names():
            text = read_internal_skill(name)
            for old in ("`wrap-up-run`", "`diagnose-run`", "`attach-stack`"):
                assert old not in text, "%s still names %s" % (name, old)

    def test_a_setup_update_removes_only_cores_own_old_copies(self):
        from ops_core.core.context import Context
        from ops_core.supervisor.workspace import initialize_workspace
        with tempfile.TemporaryDirectory() as holder:
            root = Path(holder) / "ws"
            state = Path(holder) / "state"
            root.mkdir()
            ctx = Context.create(root, environ={"OPS_STATE_DIR": str(state)})
            internal = ctx.state_dir / "skills" / "internal"
            for old in self.OLD:   # an install made before the rename
                (internal / old).mkdir(parents=True)
                (internal / old / "SKILL.md").write_text("# Internal procedure: %s\n\nold text\n" % old, encoding="utf-8")
            (internal / "wrap-up-run" / "notes.txt").write_text("the user's own file\n", encoding="utf-8")
            (internal / "attach-stack" / "SKILL.md").write_text("# My own attach procedure\n", encoding="utf-8")
            result = initialize_workspace(ctx, [])
            assert sorted(result["retired_internal"]) == ["diagnose-run", "run", "wrap-up-run"]
            installed = {p.parent.name for p in internal.glob("*/SKILL.md")}
            assert not installed & {"run", "wrap-up-run", "diagnose-run"}
            assert (internal / "wrap-up-run" / "notes.txt").is_file()          # the folder holds the user's file
            assert (internal / "attach-stack" / "SKILL.md").is_file()          # edited header: not Core's copy
            assert len(installed - {"attach-stack"}) == 14


class RoundTextTest(unittest.TestCase):
    """The order inside an item comes from the program; the texts must send the agent to it and not name another order."""
    text = SkillTextTest.text

    def test_the_check_is_run_in_every_round_and_its_answer_is_followed(self):
        assert "always run `step verify" in self.text("internal/verify-result")
        assert "Do what `next` names" in self.text("internal/verify-result")
        for relative in ("talk", "internal/orchestrate", "internal/execute-task"):
            assert "`step verify`" in self.text(relative) and "`next`" in self.text(relative), relative

    def test_the_way_of_making_is_changed_and_the_result_is_made_again(self):
        improve = self.text("internal/improve-result")
        assert "not the finished result by hand" in improve
        assert "go on with `execute-task` and `verify-result`" in improve
from tests.helpers import subprocess_pythonpath

"""One judgment of a step's kind: settings, built-in cycle, attached cycle, undeclared and conflicting declarations."""
from release_ops.ext.api import Cycle, Step
from release_ops.ledger import user_time
from release_ops.supervisor.service import begin_step, finish_step
from release_ops.supervisor.workflow import step_kind

from tests.helpers import TempRoot
from tests.test_step_commands import StepCommandTest


class StepKindTest(TempRoot):
    def counted(self, registry):
        seen = []
        registry.on("step.counted", lambda event, ctx, payload: seen.append((payload["step"], payload["kind"], payload["action"])))
        return seen

    def round(self, registry, name, kind):
        ctx, seen = self.ctx(), self.counted(registry)
        self.assertEqual(begin_step(ctx, registry, name).code, 0)
        self.assertEqual(finish_step(ctx, registry, name).code, 0)
        self.assertEqual(seen, [(name, kind, "start" if kind == "attended" else "call")])   # counted once, at the start
        self.assertEqual(user_time.Store(ctx, user_time.deep_settings(ctx)).sessions(), [])

    def test_a_step_from_the_settings_only_begins_and_ends(self):
        self.settings["user_time"] = {"attended": ["my_review"], "autonomous": ["my_batch"]}
        self.round(self.registry(), "my_review", "attended")
        self.round(self.registry(), "my_batch", "autonomous")

    def test_built_in_and_attached_cycles_give_the_same_answer(self):
        self.round(self.registry(), "talk", "attended")
        registry = self.registry()
        registry.add_cycle(Cycle("example", [Step("question", "attended"), Step("act", "autonomous")]))
        self.round(registry, "act", "autonomous")
        self.assertEqual(step_kind(registry, "question"), "attended")

    def test_an_undeclared_step_is_refused_everywhere(self):
        ctx, registry = self.ctx(), self.registry()
        self.assertIsNone(step_kind(registry, "nonsense"))
        with self.assertRaises(ValueError):
            begin_step(ctx, registry, "nonsense")
        with self.assertRaises(ValueError):
            finish_step(ctx, registry, "nonsense")

    def test_conflicting_declarations_start_nothing(self):
        self.settings["user_time"] = {"autonomous": ["talk"]}      # the built-in cycle says attended
        ctx, registry = self.ctx(), self.registry()
        seen = self.counted(registry)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            begin_step(ctx, registry, "talk")
        for command in ("start", "call"):
            result = user_time.run(ctx, registry, command, "talk")
            self.assertEqual(result.code, 1)
            self.assertIn("conflicting", " ".join(result.err))
        self.assertEqual(seen, [])
        self.assertEqual(user_time.Store(ctx, user_time.deep_settings(ctx)).events(), [])


class ConflictAfterBeginTest(StepCommandTest):
    def test_a_step_opened_before_the_conflict_can_still_be_closed(self):
        self.ok("step", "begin", "talk")
        self.settings["user_time"] = {"autonomous": ["talk"]}
        refused = self.cli("step", "begin", "talk", now="2026-11-30T09:05:00")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("conflicting", refused.stderr)
        ended = self.ok("step", "end", "talk", now="2026-11-30T09:10:00")
        self.assertEqual(ended["time"], "stopped")
        self.assertEqual(self.ok("step", "check")["open_works"], [])

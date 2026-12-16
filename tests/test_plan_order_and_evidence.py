"""Which items may run (dependencies, cycles, blocked) and what completing a run item needs (verification)."""
from ops_core.plan import PlanStore
from ops_core.plan.order import readiness

from tests.helpers import TempRoot
from tests.test_step_commands import StepCommandTest


def item(name, status="ready", depends=(), **extra):
    return dict({"id": name, "title": "item " + name, "status": status, "acceptance": ["%s is done" % name],
                 "depends_on": list(depends)}, **extra)


class ReadinessTest(TempRoot):
    def test_a_blocked_item_holds_only_what_depends_on_it(self):
        shown = readiness([item("A", "blocked", open_questions=["which date"]), item("B", depends=["A"]), item("C"),
                           item("D", "completed"), item("E", depends=["D"]), item("F", "cancelled")])
        self.assertEqual([r["id"] for r in shown["runnable"]], ["C", "E"])
        held = {r["id"]: r["reasons"] for r in shown["held"]}
        self.assertEqual(held["A"], ["blocked: which date"])
        self.assertEqual(held["B"], ["waiting for A (blocked)"])
        self.assertEqual(shown["done"], ["D"])

    def test_a_cycle_and_a_missing_dependency_are_named(self):
        shown = readiness([item("A", depends=["B"]), item("B", depends=["A"]), item("C", depends=["Z"]), item("D")])
        held = {r["id"]: r["reasons"] for r in shown["held"]}
        self.assertEqual(held["A"], ["dependency cycle A -> B -> A"])
        self.assertEqual(held["C"], ["missing dependency Z"])
        self.assertEqual([r["id"] for r in shown["runnable"]], ["D"])

    def test_depends_on_must_be_a_list_of_other_ids(self):
        store = PlanStore(self.ctx())
        for wrong in ("A", [""], ["X"]):
            with self.assertRaisesRegex(ValueError, "depends_on"):
                store.upsert(dict(item("X"), depends_on=wrong), self.ctx().now)


class EvidenceTest(TempRoot):
    def setUp(self):
        super().setUp()
        self.context = self.ctx()
        self.store = PlanStore(self.context)
        self.base = dict(item("T-1"), acceptance=["the total is 10", "the file opens"])
        self.save(self.base)
        self.store.link_work("T-1", "W-20261129-100000-abcd", self.context.now)

    def save(self, value, **extra):
        return self.store.upsert(dict(value, **extra), self.context.now)

    def rows(self, *verdicts):
        return [{"criterion": line, "verdict": verdict, "evidence": "checked"} for line, verdict in zip(self.base["acceptance"], verdicts)]

    def test_completion_without_evidence_for_every_line_is_refused(self):
        for rows in (None, [], self.rows("met"), [dict(r, evidence=" ") for r in self.rows("met", "met")]):
            extra = {} if rows is None else {"verification": rows}
            with self.assertRaisesRegex(ValueError, "verification"):
                self.save(self.base, status="completed", leftovers=[], **extra)

    def test_an_unmet_or_unknown_line_is_not_completed_until_it_is_fixed_and_checked_again(self):
        for verdict in ("unmet", "unknown"):
            with self.assertRaisesRegex(ValueError, "not completed"):
                self.save(self.base, status="completed", leftovers=[], verification=self.rows("met", verdict))
        self.save(self.base, status="in_progress", verification=self.rows("met", "unmet"))
        with self.assertRaisesRegex(ValueError, "verification"):        # the old rows are not carried into completion
            self.save(self.base, status="completed", leftovers=[])
        done = self.save(self.base, status="completed", leftovers=[], verification=self.rows("met", "met"))
        self.assertEqual(done["status"], "completed")
        again = self.save(self.base, status="completed")
        self.assertEqual(again["verification"], done["verification"])
        with self.assertRaisesRegex(ValueError, "verification"):        # changed criteria are checked again
            self.save(self.base, status="completed", acceptance=["the total is 11"])

    def test_an_item_that_never_ran_needs_the_same_evidence(self):
        """Completing by `plan upsert` alone (no step, no work record) must not skip the gate."""
        for extra in ({}, {"leftovers": []}, {"verification": [{"criterion": "T-2 is done", "verdict": "met", "evidence": "x"}]}):
            with self.assertRaisesRegex(ValueError, "requires (leftovers|verification)"):
                self.save(item("T-2", "completed"), **extra)
        done = self.save(item("T-2", "completed"), leftovers=[],
                         verification=[{"criterion": "T-2 is done", "verdict": "met", "evidence": "tests/results/x.log"}])
        self.assertEqual(done["status"], "completed")
        self.assertEqual(done["work_ids"], [])


class OrderCommandTest(StepCommandTest):
    def upsert(self, value):
        import json
        return self.ok("plan", "upsert", "--item", json.dumps(value))

    def test_next_shows_the_order_and_begin_refuses_a_held_item(self):
        self.upsert(item("A"))
        self.upsert(item("B", depends=["A"]))
        self.upsert(item("C", "blocked"))
        self.assertEqual([r["id"] for r in self.ok("plan", "next")["runnable"]], ["A"])
        for task, words in (("B", "waiting for A (ready)"), ("C", "is blocked")):
            refused = self.cli("step", "begin", "work", "--task", task)
            self.assertEqual(refused.returncode, 1)
            self.assertIn(words, refused.stderr)
        self.assertEqual(self.cli("work", "list").stdout.strip(), "")
        self.ok("step", "begin", "work", "--task", "A", "--task", "B")      # together, in one step

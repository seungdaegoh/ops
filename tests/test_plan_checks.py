"""An extension may refuse a plan item before Core saves it (registry.add_plan_check)."""
from ops_core.plan import PlanStore
from ops_core.supervisor import save_plan_item

from tests.helpers import TempRoot


def item(name, status="ready", **extra):
    return dict({"id": name, "title": "item " + name, "status": status, "acceptance": ["%s is done" % name]}, **extra)


class PlanCheckTest(TempRoot):
    def setUp(self):
        super().setUp()
        self.context = self.ctx()
        self.registry = self.registry()
        self.seen = []

    def save(self, value):
        return save_plan_item(self.context, value, self.registry)[0]

    def test_without_a_check_nothing_changes(self):
        self.assertEqual(self.save(item("A"))["status"], "ready")

    def test_a_check_sees_the_item_and_its_saved_revision_and_may_accept(self):
        self.registry.add_plan_check(lambda ctx, new, prior: self.seen.append((new["id"], prior and prior["status"])))
        self.save(item("A"))
        self.save(item("A", "in_progress"))
        self.assertEqual(self.seen, [("A", None), ("A", "ready")])

    def test_a_check_that_raises_ValueError_refuses_the_save_and_says_why(self):
        def no_big_words(ctx, new, prior):
            if "forbidden" in new["title"]:
                raise ValueError("title has a forbidden word")
        self.registry.add_plan_check(no_big_words)
        with self.assertRaisesRegex(ValueError, "no_big_words refused the item: title has a forbidden word"):
            self.save(item("A", title="a forbidden title"))
        self.assertEqual(PlanStore(self.context).list(), [])
        self.assertEqual(self.save(item("B"))["id"], "B")

    def test_a_check_that_crashes_refuses_too_a_gate_does_not_fail_open(self):
        def broken(ctx, new, prior):
            raise KeyError("oops")
        self.registry.add_plan_check(broken)
        with self.assertRaisesRegex(ValueError, "broken failed .*KeyError.*not saved"):
            self.save(item("A"))
        self.assertEqual(PlanStore(self.context).list(), [])

    def test_a_check_cannot_lift_a_core_rule(self):
        self.registry.add_plan_check(lambda ctx, new, prior: None)
        with self.assertRaisesRegex(ValueError, "requires leftovers"):
            self.save(item("A", "completed"))

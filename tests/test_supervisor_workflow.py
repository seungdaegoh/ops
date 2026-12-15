
import unittest
from ops_core.ext.api import Cycle, Step
from ops_core.ext.registry import Registry
from ops_core.supervisor.workflow import present_completed_run, route_request, step_kind


class SupervisorWorkflowTest(unittest.TestCase):
    def test_routes_retries_to_the_requested_internal_workflow(self):
        run = ("orchestrate", "execute-task", "verify-result", "finalize-work")
        assert route_request("retry", "run") == run
        assert route_request("retry", "execution") == run
        assert route_request("retry", "plan") == ("review-plan",)
        assert route_request("retry", "problem") == ("solve-problem", "verify-result", "finalize-work")

    def test_requests_use_the_new_internal_names_only(self):
        assert route_request("run") == ("orchestrate", "execute-task", "verify-result", "finalize-work")
        assert route_request("diagnose") == ("diagnose-work",)
        assert route_request("solve") == ("diagnose-work", "solve-problem", "verify-result", "orchestrate", "finalize-work")
        for intent in ("attach", "list-stacks", "sync", "detach"):
            assert route_request(intent) == ("manage-stack",)
        old = {"run", "wrap-up-run", "diagnose-run", "attach-stack"}
        from ops_core.supervisor.workflow import _ROUTES, _RETRY_TARGETS
        used = {name for names in list(_ROUTES.values()) + list(_RETRY_TARGETS.values()) for name in names}
        assert not used & old

    def test_retry_requires_a_specific_target_and_does_not_replay_cycle(self):
        with self.assertRaisesRegex(ValueError, "retry requires target"):
            route_request("retry")

    def test_registry_cycle_step_kind_is_not_inferred_when_missing(self):
        registry = Registry()
        registry.add_cycle(Cycle("example", (Step("talk", "attended"), Step("do", "autonomous"))))
        assert step_kind(registry, "talk") == "attended"
        assert step_kind(registry, "do") == "autonomous"
        assert step_kind(registry, "unknown") is None

    def test_completed_status_is_presented_before_report(self):
        seen = []
        present_completed_run({}, lambda result: seen.append("status"), lambda result: seen.append("report"))
        assert seen == ["status", "report"]


if __name__ == "__main__":
    unittest.main()

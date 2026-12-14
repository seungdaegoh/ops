"""An open work goes on under its id; a chosen retry of a finished one is a new work linked to it."""
from tests.test_step_commands import StepCommandTest


class RetryTest(StepCommandTest):
    def begin(self, *args, **kw):
        return self.ok("step", "begin", "work", *args, **kw)

    def state(self, work_id):
        import json
        return json.loads(self.cli("work", "status", work_id).stdout)

    def test_a_retry_after_finish_is_a_new_linked_work(self):
        first = self.begin("--task", "T-1")
        self.ok("step", "end", "work", "--outcome", "failed", now="2026-11-30T09:10:00")
        second = self.begin("--retry-of", first["work_id"], "--reason", "a different source", now="2026-11-30T09:20:00")
        self.assertNotEqual(second["work_id"], first["work_id"])
        self.assertEqual((second["retry_of"], second["attempt_no"]), (first["work_id"], 2))
        state = self.state(second["work_id"])
        self.assertEqual(state["task_ids"], ["T-1"])
        self.assertEqual(state["retry_reason"], "a different source")
        again = self.begin("--retry-of", first["work_id"], "--reason", "a different source", now="2026-11-30T09:21:00")
        self.assertEqual(again["work_id"], second["work_id"])               # no second attempt for the same retry
        self.ok("step", "end", "work", "--outcome", "failed", now="2026-11-30T09:30:00")
        third = self.begin("--retry-of", second["work_id"], "--reason", "another method", now="2026-11-30T09:40:00")
        self.assertEqual(third["attempt_no"], 3)

    def test_a_retry_is_refused_while_open_without_reason_or_beside_another_work(self):
        first = self.begin("--task", "T-1")
        for args, words in ((("--retry-of", first["work_id"], "--reason", "x"), "without --retry-of"),
                            (("--retry-of", first["work_id"]), "--reason")):
            refused = self.cli("step", "begin", "work", *args)
            self.assertEqual(refused.returncode, 1)
            self.assertIn(words, refused.stderr)
        self.ok("step", "end", "work", "--outcome", "failed", now="2026-11-30T09:10:00")
        other = self.begin("--task", "T-1", now="2026-11-30T09:11:00")
        refused = self.cli("step", "begin", "work", "--retry-of", first["work_id"], "--reason", "x")
        self.assertEqual(refused.returncode, 1)
        self.assertIn(other["work_id"], refused.stderr)

    def test_a_paused_work_continues_under_the_same_id(self):
        first = self.begin("--task", "T-1")
        self.ok("work", "pause", first["work_id"], now="2026-11-30T09:05:00")
        again = self.begin("--task", "T-1", now="2026-11-30T09:30:00")
        self.assertEqual(again["work_id"], first["work_id"])
        self.assertEqual(self.state(first["work_id"])["status"], "running")

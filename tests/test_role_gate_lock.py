"""What a round still has to collect (supervisor/role_gate.py), and the shared file lock (core/lock.py)."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from ops_core.core import lock
from ops_core.supervisor import role_gate


def result(procedure, plugin, **extra):
    return {"event_type": "step", "role_result": dict(procedure=procedure, plugin=plugin, **extra)}


class RoleGateTest(unittest.TestCase):
    def test_a_round_starts_after_the_last_check(self):
        events = [result("plan", "p"), {"event_type": "verify"}, result("improve-result", "p")]
        self.assertEqual(role_gate.since_last_check(events), events[2:])
        self.assertEqual(role_gate.since_last_check(events[:1]), events[:1])

    def test_a_failed_or_cancelled_dispatch_is_not_a_result(self):
        events = [result("plan", "a"), result("plan", "b", error="boom"), result("plan", "c", cancelled=True),
                  {"event_type": "step"}]
        self.assertEqual(role_gate.collected(events), {("plan", "a")})

    def test_each_plugin_of_a_procedure_is_required(self):
        rows = [{"plugin": "a"}, {"plugin": "b"}]
        with mock.patch.object(role_gate.skills, "methods", return_value=rows):
            self.assertEqual(role_gate.missing(None, "run", [result("plan", "a")], ["plan"]), ["plan (plugin b)"])
        self.assertIn("plan (plugin b)", role_gate.ask(["plan (plugin b)"]))


class LockTest(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)

    def test_a_second_holder_waits_until_the_first_lets_go(self):
        path, order = self.folder / "l", []
        with path.open("a") as first:
            lock.lock_exclusive(first)

            def second():
                with path.open("a") as handle:
                    lock.lock_exclusive(handle)
                    order.append("second")
                    lock.unlock(handle)

            thread = threading.Thread(target=second)
            thread.start()
            thread.join(0.3)
            order.append("first still holds")
            lock.unlock(first)
        thread.join(5)
        self.assertEqual(order, ["first still holds", "second"])

    def test_replace_tries_again_when_the_target_is_held(self):
        source, target = self.folder / "s", self.folder / "t"
        source.write_text("new")
        real, calls = os.replace, []

        def held(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("in use")
            real(a, b)

        with mock.patch.object(lock.os, "replace", held):
            lock.replace_atomic(source, target, first_delay=0)
        self.assertEqual((len(calls), target.read_text()), (3, "new"))
        with mock.patch.object(lock.os, "replace", side_effect=PermissionError("in use")):
            with self.assertRaises(PermissionError):
                lock.replace_atomic(target, source, attempts=2, first_delay=0)


if __name__ == "__main__":
    unittest.main()

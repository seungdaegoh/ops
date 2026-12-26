"""A plugin can hold an item from starting; a check that fails holds it too."""
import json
import unittest

from tests.helpers import make_plugin
from tests.test_plugins import PluginCase


class StartCheckTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)
        folder = make_plugin(self.root / "hold-kit", "hold-kit", steps=("work",), module=(
            "def check(ctx, task):\n    if task == 'boom':\n        raise RuntimeError('x')\n    return 'held by rule' if task == 'a' else None\n"
            "def register(registry):\n    registry.add_start_check(check)\n"))
        self.add(folder)
        for name in ("a", "b", "boom"):
            self.ok("plan", "upsert", "--item", json.dumps({"id": name, "title": name, "status": "ready", "acceptance": "done"}))

    def test_only_the_free_item_starts(self):
        for name, word in (("a", "held by rule"), ("boom", "start check failed")):
            done = self.cli("step", "begin", "work", "--task", name)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn(word, done.stderr + done.stdout)
        self.assertEqual(self.cli("step", "begin", "work", "--task", "b").returncode, 0)


if __name__ == "__main__":
    unittest.main()

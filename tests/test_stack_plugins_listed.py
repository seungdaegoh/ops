"""`stack inspect` names the plugin folders inside a stack, so that connecting it can offer them too."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ops_core.ext.stacks import inspect_stack


class StackPluginsListedTest(unittest.TestCase):
    def test_top_and_first_level_folders_with_a_manifest_are_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            stack = root / "stack"
            for folder in ("adapter", "docs", "deep/er", ".hidden"):
                (stack / folder).mkdir(parents=True)
            for folder in ("adapter", "deep/er", ".hidden"):
                (stack / folder / "plugin.json").write_text("{}", encoding="utf-8")
            found = inspect_stack(SimpleNamespace(root=root), "stack")["plugins"]
            self.assertEqual(found, [str(stack / "adapter")])

"""`stack inspect` names the plugin folders inside a stack, so that connecting it can offer them too."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ops_core.cli import main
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

    def test_attach_names_the_plugins_it_did_not_add(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            stack = root / "stack"
            (stack / "adapter").mkdir(parents=True)
            (stack / "adapter" / "plugin.json").write_text("{}", encoding="utf-8")
            (stack / "note.md").write_text("note\n", encoding="utf-8")
            (root / "ops.json").write_text("{}\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--root", str(root), "stack", "attach", "stack"]), 0)
            answer = json.loads(out.getvalue())
            self.assertEqual(answer["plugins_not_added"], [str(stack / "adapter")])
            self.assertIn("plugin inspect", answer["next"])

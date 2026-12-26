"""`setup` writes the conversation-log extension into a new ops.json, so person time follows presence by default.
Without a conversation log for the project the extension changes nothing (the wall clock stays)."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ops_core.cli import main

EXTENSIONS = ["ops_core.extensions.conversation_logs", "ops_core.extensions.usage_logs"]


def setup(root):
    with contextlib.redirect_stdout(io.StringIO()):
        return main(["--root", str(root), "setup", "--tools", "none"])


class SetupExtensionsTest(unittest.TestCase):
    def folder(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        return Path(holder.name) / "project"

    def test_a_new_ops_json_lists_the_conversation_log_extension(self):
        root = self.folder()
        self.assertEqual(setup(root), 0)
        self.assertEqual(json.loads((root / "ops.json").read_text())["extensions"], EXTENSIONS)

    def test_an_existing_ops_json_keeps_its_extensions(self):
        root = self.folder()
        root.mkdir()
        (root / "ops.json").write_text(json.dumps({"extensions": []}), encoding="utf-8")
        self.assertEqual(setup(root), 0)
        self.assertEqual(json.loads((root / "ops.json").read_text())["extensions"], [])

    def test_setup_twice_does_not_list_it_again(self):
        root = self.folder()
        setup(root)
        setup(root)
        self.assertEqual(json.loads((root / "ops.json").read_text())["extensions"], EXTENSIONS)

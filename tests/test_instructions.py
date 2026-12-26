"""`setup` writes the talk section in AGENTS.md and CLAUDE.md and never changes the user's own text."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from ops_core.cli import main
from ops_core.supervisor.instructions import END, START


def setup(root, *args):
    text = io.StringIO()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(io.StringIO()):
        assert main(["--root", str(root), "setup", *args]) == 0
    return text.getvalue()


class InstructionsTest(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve() / "project"
        self.root.mkdir()

    def read(self, name):
        return (self.root / name).read_bytes()

    def test_new_files_get_one_section_however_often_setup_runs(self):
        setup(self.root)
        first = self.read("AGENTS.md")
        setup(self.root)
        self.assertEqual(self.read("AGENTS.md"), first)
        for name in ("AGENTS.md", "CLAUDE.md"):
            self.assertEqual(self.read(name).count(START.encode()), 1)

    def test_the_users_file_is_kept_until_adding_is_asked(self):
        mine = b"# mine\r\nkeep this\r\n"
        (self.root / "AGENTS.md").write_bytes(mine)
        self.assertIn("not added:", setup(self.root))
        setup(self.root)
        self.assertEqual(self.read("AGENTS.md"), mine)
        setup(self.root, "--add-instructions")
        setup(self.root, "--add-instructions")
        text = self.read("AGENTS.md")
        self.assertTrue(text.startswith(mine))
        self.assertEqual(text.count(START.encode()), 1)
        self.assertNotIn(b"\n", text.replace(b"\r\n", b""))

    def test_only_the_marked_part_is_updated(self):
        (self.root / "AGENTS.md").write_text("before\n%s\nold words\n%s\nafter\n" % (START, END), encoding="utf-8")
        setup(self.root)
        text = self.read("AGENTS.md").decode("utf-8")
        self.assertNotIn("old words", text)
        self.assertTrue(text.startswith("before"))
        self.assertIn("after", text)

    def test_no_tools_means_no_files(self):
        setup(self.root, "--tools", "none")
        self.assertFalse((self.root / "AGENTS.md").exists())

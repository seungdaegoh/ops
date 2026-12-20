"""`stack create`: a new extension of the user's own, attached, or nothing at all."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


class CreateExtensionTest(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve() / "project"
        self.root.mkdir()
        self.env = dict(os.environ, PYTHONPATH=str(SRC))
        self.env.pop("OPS_STATE_DIR", None)
        self.assertEqual(self.cli("setup").returncode, 0)

    def cli(self, *args, text=""):
        return subprocess.run([sys.executable, "-m", "ops_core.cli", "--root", str(self.root), *args], input=text,
                              capture_output=True, text=True, env=self.env, timeout=60)

    def rows(self):
        return json.loads(self.cli("stack", "list").stdout)["stacks"]

    def files(self, name):
        return sorted(p.relative_to(self.root / name).as_posix() for p in (self.root / name).rglob("*") if p.is_file())

    def test_an_empty_answer_creates_a_documents_only_stack_and_attaches_it(self):
        before = json.loads((self.root / "ops.json").read_text())
        done = self.cli("stack", "create", text="\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("`ops-extension`", done.stderr)
        self.assertNotIn("approve", done.stderr)                 # there is no code, so nothing to approve
        out = json.loads(done.stdout)
        self.assertEqual(self.files("ops-extension"), out["files"])
        self.assertEqual(out["files"], ["README.md", "RULES.md", "skills/extend-ops-extension/SKILL.md", "stack.json"])
        row = self.rows()[0]                                     # a new process restores it
        self.assertEqual((row["name"], row["status"], row["code"], row["plan_owner"]), ("ops-extension", "ok", None, False))
        self.assertEqual(json.loads((self.root / "ops.json").read_text()), before)
        self.assertIn("extend-ops-extension", [s["name"] for s in json.loads(self.cli("skill", "list").stdout)["skills"]])

    def test_a_typed_name_and_a_given_name(self):
        self.assertEqual(self.cli("stack", "create", text="my_helpers\n").returncode, 0)
        done = self.cli("stack", "create", "Second-One")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("default folder", done.stderr)
        self.assertEqual(sorted(r["name"] for r in self.rows()), ["Second-One", "my_helpers"])
        self.assertFalse((self.root / "ops-extension").exists())

    def test_no_answer_for_fifteen_seconds_creates_the_default(self):
        started = time.monotonic()
        process = subprocess.Popen([sys.executable, "-m", "ops_core.cli", "--root", str(self.root), "stack", "create"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env)
        try:
            self.assertEqual(process.wait(timeout=45), 0)
        finally:
            process.stdin.close()
            process.stdout.close()
            process.stderr.close()
        waited = time.monotonic() - started
        self.assertTrue(15 <= waited < 25, waited)
        self.assertTrue((self.root / "ops-extension" / "stack.json").is_file())

    def test_refusals_write_nothing_and_keep_what_is_there(self):
        (self.root / "taken").mkdir()
        (self.root / "taken" / "mine.txt").write_text("keep", encoding="utf-8")
        (self.root / "a_file").write_text("keep", encoding="utf-8")
        before = sorted(p.name for p in self.root.iterdir())
        for name in ("taken", "a_file", "ops", "../outside", "a/b", "1abc", ".hidden", "x" * 65):
            done = self.cli("stack", "create", name)
            self.assertNotEqual(done.returncode, 0, name)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)
        self.assertFalse((self.root.parent / "outside").exists())
        self.assertEqual((self.root / "taken" / "mine.txt").read_text(), "keep")
        self.assertEqual(self.rows(), [])

    def test_a_failed_attach_leaves_no_folder(self):
        from unittest import mock

        from ops_core.core.context import Context
        from ops_core.ext import scaffold

        ctx = Context.create(self.root, environ={})
        with mock.patch.object(scaffold.StackStore, "attach", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                scaffold.create(ctx, "ops-extension")
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith((".new-extension", "ops-extension"))], [])


if __name__ == "__main__":
    unittest.main()

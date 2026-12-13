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
        self.env.pop("RELEASE_OPS_STATE_DIR", None)
        self.assertEqual(self.cli("setup").returncode, 0)

    def cli(self, *args, text=""):
        return subprocess.run([sys.executable, "-m", "release_ops.cli", "--root", str(self.root), *args], input=text,
                              capture_output=True, text=True, env=self.env, timeout=60)

    def rows(self):
        return json.loads(self.cli("stack", "list").stdout)["stacks"]

    def test_an_empty_answer_creates_the_default_and_attaches_it_without_taking_the_plan(self):
        before = json.loads((self.root / "ops.json").read_text())
        done = self.cli("stack", "create", text="\ny\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("`ops-extension`", done.stderr)
        self.assertIn("Type y to approve", done.stderr)
        out = json.loads(done.stdout)
        self.assertTrue(out["code_enabled"])
        self.assertEqual(sorted(p.relative_to(self.root / "ops-extension").as_posix()
                                for p in (self.root / "ops-extension").rglob("*") if p.is_file() and "__pycache__" not in p.parts),
                         out["files"])
        row = self.rows()[0]                                     # a new process restores it
        self.assertEqual((row["name"], row["status"], row["code"], row["plan_owner"]), ("ops-extension", "ok", "enabled", False))
        self.assertEqual(json.loads((self.root / "ops.json").read_text()), before)
        status = self.cli("status")
        self.assertIn("extend-ops-extension", status.stdout)
        self.assertIn("extend-ops-extension", [s["name"] for s in json.loads(self.cli("skill", "list").stdout)["skills"]])

    def test_without_a_yes_the_code_stays_off_until_approved(self):
        for name, text in (("silent", ""), ("declined", "n\n"), ("blank", "\n")):
            done = self.cli("stack", "create", name, text=text)
            self.assertEqual(done.returncode, 0, done.stderr)
            out = json.loads(done.stdout)
            self.assertFalse(out["code_enabled"], name)
            self.assertIn("stack approve %s --sha %s" % (name, out["code_sha256"]), out["code_approval"])
        self.assertNotIn("ext_silent", self.cli("status").stdout)
        self.assertIn("extend-silent", [s["name"] for s in json.loads(self.cli("skill", "list").stdout)["skills"]])
        self.assertEqual(self.cli("stack", "approve", "silent", "--sha", out["code_sha256"]).returncode, 2)     # another one's digest
        sha = next(r for r in self.rows() if r["name"] == "silent")["code_sha256"]
        self.assertEqual(self.cli("stack", "approve", "silent", "--sha", sha).returncode, 0)
        self.assertEqual(next(r for r in self.rows() if r["name"] == "silent")["code"], "enabled")

    def test_a_typed_name_and_a_given_name(self):
        self.assertEqual(self.cli("stack", "create", text="my_helpers\nyes\n").returncode, 0)
        done = self.cli("stack", "create", "Second-One", text="y\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("default folder", done.stderr)
        self.assertEqual(sorted((r["name"], r["code"]) for r in self.rows()), [("Second-One", "enabled"), ("my_helpers", "enabled")])
        self.assertFalse((self.root / "ops-extension").exists())

    def test_no_answer_for_fifteen_seconds_creates_the_default(self):
        started = time.monotonic()
        process = subprocess.Popen([sys.executable, "-m", "release_ops.cli", "--root", str(self.root), "stack", "create"],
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
        self.assertNotEqual(self.rows()[0]["code"], "enabled")          # silence does not approve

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

    def test_two_names_that_would_share_a_module_are_refused(self):
        self.assertEqual(self.cli("stack", "create", "my-ext").returncode, 0)
        self.assertNotEqual(self.cli("stack", "create", "my_ext").returncode, 0)
        self.assertFalse((self.root / "my_ext").exists())

    def test_a_failed_attach_leaves_no_folder(self):
        from unittest import mock

        from release_ops.core.context import Context
        from release_ops.ext import scaffold

        ctx = Context.create(self.root, environ={})
        with mock.patch.object(scaffold.StackStore, "attach", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                scaffold.create(ctx, "ops-extension")
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith((".new-extension", "ops-extension"))], [])

    def test_adding_a_part_needs_a_new_approval_and_then_runs(self):
        self.assertEqual(self.cli("stack", "create", "grow", text="y\n").returncode, 0)
        module = self.root / "grow" / "src" / "ext_grow" / "__init__.py"
        module.write_text(module.read_text().replace(
            "    registry.add_status_section(Status())\n",
            "    registry.add_status_section(Status())\n    from release_ops.ext.api import Cycle, Step\n"
            "    registry.add_cycle(Cycle('grow-review', [Step('grow-ask', 'attended'), Step('grow-do', 'autonomous')]))\n"),
            encoding="utf-8")
        self.assertEqual(self.cli("stack", "sync").returncode, 0)
        row = self.rows()[0]
        self.assertNotEqual(row["code"], "enabled")
        self.assertNotIn("grow-review", self.cli("cycle", "list").stdout)
        self.assertEqual(self.cli("stack", "approve", "grow", "--sha", row["code_sha256"]).returncode, 0)
        self.assertIn("grow-review", self.cli("cycle", "list").stdout)


if __name__ == "__main__":
    unittest.main()

"""Declared stacks through the command line: each call is a new process, as in real use."""
import unittest
import tempfile
import json
import os
import subprocess
import sys
from pathlib import Path


from ops_core.core.context import Context
from ops_core.ext.registry import Registry
from ops_core.ext.stacks import StackStore, inspect_stack
from ops_core.plan.view import sync_view

SRC = Path(__file__).resolve().parents[1] / "src"

MODULE = '''
class Hello:
    name = "demo-hello"

    def add_cli(self, subparsers):
        subparsers.add_parser(self.name).set_defaults(func=self.run)

    def run(self, ctx, registry, args):
        print("hello from the stack")
        return 0

def register(registry):
    registry.add_command(Hello())
'''


def cli(ws, *args, stdin=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPS")}
    env.update(PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-m", "ops_core.cli", "--root", str(ws), *args],
                          capture_output=True, text=True, env=env, input=stdin, cwd=str(ws))


def ok(ws, *args, **kwargs):
    done = cli(ws, *args, **kwargs)
    assert done.returncode == 0, done.stderr + done.stdout
    return done


def out(ws, *args):
    return json.loads(ok(ws, *args).stdout)


def skill(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text("---\nname: %s\ndescription: %s skill\n---\n" % (name, name), encoding="utf-8")


def make_library(ws, name="lib", module="demo_stack_module", **changes):
    lib = ws / name
    skill(lib / "skills" / "folder-a", "review")
    skill(lib / "generated" / "copy", "review")          # not declared: must not be registered
    (lib / "code" / module).mkdir(parents=True)
    (lib / "code" / module / "__init__.py").write_text(MODULE, encoding="utf-8")
    (lib / "generated" / "output.py").write_text("x = 1\n", encoding="utf-8")
    declaration = {"name": name, "api_version": 1, "sources": [{"path": ".", "skills": ["skills"]}],
                   "module": {"name": module, "path": "code"}, "code": ["code"], "requires": ["ops>=0.1.0.dev0"]}
    declaration.update(changes)
    (lib / "stack.json").write_text(json.dumps(declaration), encoding="utf-8")
    return lib




def attach_all(ws, name="lib"):
    digest = out(ws, "stack", "inspect", name)["code_sha256"]
    return out(ws, "stack", "attach", name, "--approve-code", digest)


def settings(ws):
    return json.loads((ws / "ops.json").read_text(encoding="utf-8"))


class StackDeclarationTest(unittest.TestCase):
    def fresh(self):
        """A new temporary folder (and, for stack tests, a workspace that has run setup)."""
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        tmp_path = Path(holder.name)
        ws = tmp_path / "ws"
        ws.mkdir()
        ok(ws, "setup")
        return ws, tmp_path

    def test_only_declared_skills_and_code_count(self):
        ws, tmp_path = self.fresh()
        lib = make_library(ws)
        summary = inspect_stack(Context.create(ws, environ={}), lib)
        assert [item["name"] for item in summary["skills"]] == ["review"]
        assert summary["code_files"] == 1
        (lib / "generated" / "output.py").write_text("x = 2\n", encoding="utf-8")
        assert inspect_stack(Context.create(ws, environ={}), lib)["code_sha256"] == summary["code_sha256"]

    def test_bad_declarations_are_rejected(self):
        for changes in [
        {"sources": [{"path": ".", "skills": ["../elsewhere"]}]},
        {"sources": [{"path": ".", "skills": ["nope"]}]},
        {"config_blocks": {"limits": {}}},
        {"requires": ["ops>=9.0"]},
        {"requires": ["ops>=0.1.0"]},
        {"plan_source": "todo.md"},
        {"roles": {"solve": "skills/folder-a"}},
        {"code": ["skills"]},
        {"api_version": 2},
    ]:
            with self.subTest(changes=changes):
                ws, tmp_path = self.fresh()
                make_library(ws, **changes)
                done = cli(ws, "stack", "attach", "lib")
                assert done.returncode == 2, done.stdout
                assert out(ws, "stack", "list")["stacks"] == []

    def test_approved_stack_is_restored_in_a_new_process(self):
        ws, tmp_path = self.fresh()
        make_library(ws)
        before = settings(ws)
        attached = attach_all(ws)
        assert attached["pending"] == []
        assert settings(ws) == before                          # a stack never takes over a setting or the plan

        assert out(ws, "stack", "list")["stacks"][0]["code"] == "enabled"
        assert "hello from the stack" in ok(ws, "demo-hello").stdout
        assert [item["name"] for item in out(ws, "skill", "list")["skills"]] == ["review"]
        shown = out(ws, "skill", "show", "review")
        assert shown["stack"] == "lib" and shown["library_root"] == str((ws / "lib").resolve())

        out(ws, "stack", "detach", "lib")
        assert cli(ws, "demo-hello").returncode != 0

    def test_stack_code_may_only_add_commands(self):
        for call in ('registry.on("work.finished", print)', 'registry.add_plan_check(print)',
                     'registry.add_stage_handler("verify", print)'):
            with self.subTest(call=call):
                ws, tmp_path = self.fresh()
                lib = make_library(ws)
                (lib / "code" / "demo_stack_module" / "__init__.py").write_text(
                    "def register(registry):\n    %s\n" % call, encoding="utf-8")
                attach_all(ws)
                listed = ok(ws, "stack", "list")
                assert "may only add commands" in listed.stderr, listed.stderr

    def test_changed_code_stays_off_until_approved_again(self):
        ws, tmp_path = self.fresh()
        lib = make_library(ws)
        attach_all(ws)
        (lib / "code" / "demo_stack_module" / "__init__.py").write_text(MODULE + "\n# changed\n", encoding="utf-8")
        listed = ok(ws, "stack", "list")
        assert json.loads(listed.stdout)["stacks"][0]["code"] == "code changed since it was approved"
        assert "code changed" in listed.stderr
        assert "code changed" in ok(ws, "ledger", "sync").stderr      # the missing collector is not silent
        assert cli(ws, "demo-hello").returncode != 0
        assert out(ws, "stack", "sync")["warnings"]
        assert cli(ws, "stack", "approve", "lib", "--sha", "0" * 64).returncode == 2
        digest = out(ws, "stack", "inspect", "lib")["code_sha256"]
        assert out(ws, "stack", "approve", "lib", "--sha", digest)["code"] == "enabled"
        ok(ws, "demo-hello")

    def test_wrong_digest_attaches_nothing(self):
        ws, tmp_path = self.fresh()
        make_library(ws)
        done = cli(ws, "stack", "attach", "lib", "--approve-code", "0" * 64)
        assert done.returncode == 1
        assert out(ws, "stack", "list")["stacks"] == []
        assert cli(ws, "demo-hello").returncode != 0

    def test_code_stays_pending_without_approval(self):
        ws, tmp_path = self.fresh()
        make_library(ws)
        before = settings(ws)
        attached = out(ws, "stack", "attach", "lib")
        assert attached["pending"] == ["code approval"]
        assert settings(ws) == before
        assert cli(ws, "demo-hello").returncode != 0

    def test_a_second_stack_with_the_same_skill_name_is_prefixed(self):
        ws, tmp_path = self.fresh()
        make_library(ws)
        make_library(ws, name="other", module="other_stack_module")
        out(ws, "stack", "attach", "lib")
        out(ws, "stack", "attach", "other")
        assert sorted(item["name"] for item in out(ws, "skill", "list")["skills"]) == ["other-review", "review"]
        ok(ws, "skill", "show", "other-review")
        out(ws, "stack", "detach", "lib")
        assert [item["name"] for item in out(ws, "skill", "list")["skills"]] == ["review"]

    def test_missing_source_does_not_stop_core(self):
        ws, tmp_path = self.fresh()
        lib = make_library(ws)
        attach_all(ws)
        lib.rename(ws / "moved-away")
        assert "missing" in ok(ws, "doctor").stdout
        assert out(ws, "stack", "list")["stacks"][0]["status"] == "missing"
        assert out(ws, "stack", "sync")["warnings"]
        out(ws, "stack", "detach", "lib")

    def test_paths_are_stored_relative_so_the_workspace_can_move(self):
        ws, tmp_path = self.fresh()
        make_library(ws)
        attach_all(ws)
        stored = json.loads((ws / "ops" / "attached.json").read_text(encoding="utf-8"))["stacks"][0]
        assert stored["source"] == "lib"
        assert stored["skills"][0]["path"] == "lib/skills/folder-a/SKILL.md"
        moved = tmp_path / "moved"
        ws.rename(moved)
        assert out(moved, "stack", "list")["stacks"][0]["code"] == "enabled"
        ok(moved, "demo-hello")

    def test_module_found_outside_the_reviewed_folder_is_refused(self):
        ws, tmp_path = self.fresh()
        lib = make_library(ws)
        data = json.loads((lib / "stack.json").read_text(encoding="utf-8"))
        data["module"]["name"] = "json"
        (lib / "stack.json").write_text(json.dumps(data), encoding="utf-8")
        attach_all(ws)
        ctx = Context.create(ws, environ={})
        registry = Registry()
        StackStore(ctx).restore(registry)
        assert registry.loaded[0][1] == "failed" and "outside the reviewed folder" in registry.loaded[0][2]

    def test_plugins_cannot_declare_core_settings(self):
        with self.assertRaises(ValueError):
            Registry().add_config_block("limits", {})

    def test_view_null_writes_nothing(self):
        ws, tmp_path = self.fresh()
        (ws / "todo.md").unlink()
        ctx = Context.create(ws, environ={}, layers=[("test", {"plan": {"view": None}})])
        assert sync_view(ctx, [])["written"] is False
        assert not (ws / "todo.md").exists()



if __name__ == "__main__":
    unittest.main()

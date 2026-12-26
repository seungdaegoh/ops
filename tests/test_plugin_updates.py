"""`plugin add --follow-updates`: a published update applies on its own, everything else still needs the user's approval."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from tests.helpers import make_plugin, subprocess_pythonpath
from tests.test_plugins import PASS, PluginCase
from tests.test_rounds import SRC, TZ


class UpdatesCase(PluginCase):
    PLACE = "ops-extension"             # the plugin is a folder of a larger repository

    def setUp(self):
        super().setUp()
        self.remote, self.author, self.clone = self.root / "remote.git", self.root / "author", self.root / "clone"
        self.source, self.folder = self.author / self.PLACE, self.clone / self.PLACE
        make_plugin(self.source, "check", module=PASS, points=("verify",), steps=("work",))
        self.git(self.root, "init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git(self.author, "init", "-q", "-b", "main")
        self.git(self.author, "remote", "add", "origin", str(self.remote))
        self.publish()
        self.git(self.root, "clone", "-q", str(self.remote), str(self.clone))

    def git(self, folder, *args):
        return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def cli(self, *args, now="2026-11-30T09:00:00"):          # the shared helper has no PATH to Git on Windows
        self.write_settings()
        env = {key: value for key, value in os.environ.items() if not key.startswith(("OPS_", "GIT_"))}
        env.update(PYTHONPATH=subprocess_pythonpath(str(SRC)), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-m", "ops_core.cli", "--root", str(self.root), "--now", now + TZ, *args],
                              cwd=self.cwd, env=env, capture_output=True, text=True)

    def publish(self, push=True):
        self.git(self.author, "add", "-A")
        self.git(self.author, "commit", "-q", "-m", "v")
        if push:
            self.git(self.author, "push", "-q", "-u", "origin", "main")

    def update(self):
        self.change(self.code_file(self.source))
        self.publish()
        self.git(self.folder, "pull", "-q", "--ff-only")


@unittest.skipUnless(shutil.which("git"), "Git is not installed")
class FollowUpdatesTest(UpdatesCase):
    def test_a_published_update_applies_and_is_recorded(self):
        first = self.add(self.folder, "--follow-updates")
        self.update()
        listed = self.cli("plugin", "list")
        row = json.loads(listed.stdout)["plugins"][0]
        self.assertEqual((row["status"], len(row["updates"])), ("active", 1), listed.stderr)
        self.assertNotEqual(row["sha256"], first["sha256"])
        self.assertEqual(row["follow"]["commit"], self.git(self.folder, "rev-parse", "HEAD"))
        self.assertIn("was updated", listed.stderr)
        self.assertNotIn("was updated", self.cli("plugin", "list").stderr)                # said once
        self.begin()
        self.ok("step", "verify", "work", "--criteria", "met")                            # its check runs

    def test_without_the_option_an_update_needs_approval(self):
        self.add(self.folder)
        self.update()
        self.assertEqual(self.listed(), {"check": "broken"})
        since = self.ok("plugin", "inspect", str(self.folder))["since_approval"]
        self.assertEqual((since["same"], since["changed"], since["added"]), (False, ["src/ext_check/__init__.py"], []))
        self.add(self.folder)
        self.assertEqual(self.listed(), {"check": "active"})

    def test_an_edit_in_the_folder_is_not_an_update(self):
        self.add(self.folder, "--follow-updates")
        self.change(self.code_file(self.folder))
        self.assertEqual(self.listed(), {"check": "broken"})
        self.git(self.folder, "update-index", "--assume-unchanged", "src/ext_check/__init__.py")      # hidden from `git status`
        self.assertEqual(self.listed(), {"check": "broken"})
        self.git(self.folder, "update-index", "--no-assume-unchanged", "src/ext_check/__init__.py")
        self.git(self.folder, "commit", "-qam", "local only")
        self.assertEqual(self.listed(), {"check": "broken"})
        self.assertIn("is not on refs/remotes/origin/main", self.cli("status").stderr)

    def test_an_ignored_file_is_not_an_update(self):
        self.add(self.folder, "--follow-updates")
        (self.clone / ".git" / "info" / "exclude").write_text("extra.py\n", encoding="utf-8")
        (self.folder / "src" / "ext_check" / "extra.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(self.git(self.folder, "status", "--porcelain"), "")
        self.assertEqual(self.listed(), {"check": "broken"})

    def test_an_older_version_and_another_repository_are_refused(self):
        self.update()
        self.add(self.folder, "--follow-updates")
        self.git(self.folder, "checkout", "-q", "HEAD~1")
        self.assertEqual(self.listed(), {"check": "broken"})
        self.git(self.folder, "checkout", "-q", "main")
        self.assertEqual(self.listed(), {"check": "active"})
        self.git(self.folder, "remote", "set-url", "origin", str(self.author))
        self.change(self.code_file(self.source))
        self.publish(push=False)
        self.git(self.folder, "pull", "-q", "--ff-only")
        self.assertEqual(self.listed(), {"check": "broken"})

    def test_an_update_that_takes_part_in_more_asks_again(self):
        self.add(self.folder, "--follow-updates")
        path = self.source / "plugin.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), steps=["work", "talk"])), encoding="utf-8")
        self.publish()
        self.git(self.folder, "pull", "-q", "--ff-only")
        self.assertIn("more than was approved: steps talk", self.cli("status").stderr)
        self.assertEqual(self.ok("plugin", "inspect", str(self.folder))["since_approval"]["wider"], ["steps talk"])
        self.add(self.folder)                                      # approved again; its updates are still followed
        self.update()
        self.assertEqual(self.listed(), {"check": "active"})

    def test_an_update_that_does_not_load_stays_broken(self):
        self.add(self.folder, "--follow-updates")
        self.code_file(self.source).write_text("raise RuntimeError('no')\n", encoding="utf-8")
        self.publish()
        self.git(self.folder, "pull", "-q", "--ff-only")
        self.assertEqual(self.listed(), {"check": "broken"})

    def test_following_can_be_ended_and_needs_a_published_version(self):
        self.add(self.folder, "--follow-updates")
        self.assertNotIn("follow", self.add(self.folder, "--no-follow-updates"))
        self.update()
        self.assertEqual(self.listed(), {"check": "broken"})
        self.change(self.code_file(self.folder))
        refused = self.cli("plugin", "add", str(self.folder), "--approve", self.sha(self.folder), "--follow-updates")
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("updates cannot be followed", refused.stderr)

    def test_a_token_in_the_address_is_not_stored(self):
        self.git(self.folder, "remote", "set-url", "origin", "https://user:secret@example.invalid/x.git")
        self.assertEqual(self.add(self.folder, "--follow-updates")["follow"]["url"], "https://example.invalid/x.git")


@unittest.skipUnless(shutil.which("git"), "Git is not installed")
class PluginAtTheTopTest(UpdatesCase):
    PLACE = "."

    def test_a_published_update_applies(self):
        self.add(self.folder, "--follow-updates")
        self.update()
        self.assertEqual(self.listed(), {"check": "active"})


class StackDocumentsTest(PluginCase):
    def test_a_new_skill_of_a_declared_stack_is_seen_without_sync(self):
        folder = self.root / "library"
        for name in ("one", "two"):
            path = folder / "skills" / name / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text("---\nname: %s\ndescription: d\n---\n" % name, encoding="utf-8")
            if name == "one":
                (folder / "stack.json").write_text(json.dumps({"name": "library", "api_version": 1,
                                                               "sources": [{"path": ".", "skills": ["skills"]}]}), encoding="utf-8")
                self.ok("stack", "attach", str(folder))
        self.assertIn('"two"', self.cli("skill", "list").stdout)


if __name__ == "__main__":
    unittest.main()

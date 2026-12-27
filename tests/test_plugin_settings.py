"""Settings a plugin brings: shown first, written only on approval, never over the user's value without their choice."""
import json
import unittest

from tests.helpers import make_plugin
from tests.test_plugins import PluginCase

BROUGHT = {"demo_kit": {"size": 2, "mode": "a"}, "timezone": "Asia/Taipei", "reset": {"day": "Sunday", "time": "06:00"}}


class SettingsTest(PluginCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.cli("setup").returncode, 0)
        self.folder = make_plugin(self.root / "demo-kit", "demo-kit", steps=("work",), settings=BROUGHT)

    def on_disk(self):
        return json.loads((self.root / "ops.json").read_text(encoding="utf-8"))

    def test_inspect_shows_and_only_approval_writes(self):
        before = self.on_disk()
        shown = self.ok("plugin", "inspect", str(self.folder))["settings_plan"]
        self.assertEqual(sorted(shown["add"]), ["demo_kit.mode", "demo_kit.size", "reset"])
        self.assertEqual(list(shown["differs"]), ["timezone"])                   # setup wrote UTC
        self.assertNotEqual(self.cli("plugin", "add", str(self.folder), "--approve", "0" * 64).returncode, 0)
        self.assertEqual(self.on_disk(), before)
        self.add(self.folder)
        now = self.on_disk()
        self.assertEqual((now["demo_kit"], now["reset"], now["timezone"]), (BROUGHT["demo_kit"], BROUGHT["reset"], "UTC"))
        self.add(self.folder)                                                    # again: nothing doubles
        self.assertEqual(self.on_disk(), now)

    def test_the_users_choice_and_their_later_change_are_kept(self):
        self.add(self.folder, "--use-setting", "timezone")
        self.assertEqual(self.on_disk()["timezone"], "Asia/Taipei")
        data = self.on_disk()
        data["demo_kit"]["size"] = 9
        (self.root / "ops.json").write_text(json.dumps(data), encoding="utf-8")
        out = self.ok("plugin", "remove", "demo-kit", "--remove-settings")
        self.assertEqual(out["removed_settings"], {"demo_kit.mode": "a"})
        now = self.on_disk()
        self.assertEqual((now["demo_kit"], now["timezone"], now["reset"]), ({"size": 9}, "Asia/Taipei", BROUGHT["reset"]))

    def test_core_settings_cannot_be_brought(self):
        for key in ("limits", "extensions", "entry_points", "plan"):
            bad = make_plugin(self.root / ("bad-" + key), "bad", steps=("work",), settings={key: {"a": 1}})
            self.assertNotEqual(self.cli("plugin", "inspect", str(bad)).returncode, 0, key)

    def test_a_work_id_alias_can_be_brought_and_nothing_else_of_work(self):
        folder = make_plugin(self.root / "alias-kit", "alias-kit", steps=("work",),
                             settings={"work": {"exec_env_aliases": ["DEMO_WORK_ID"]}})
        self.add(folder)
        self.assertEqual(self.on_disk()["work"], {"exec_env_aliases": ["DEMO_WORK_ID"]})
        for number, value in enumerate(({"exec_env_aliases": ["PATH"]}, {"exec_env_aliases": "DEMO_WORK_ID"}, {"other": 1})):
            bad = make_plugin(self.root / ("bad-alias-%d" % number), "bad", steps=("work",), settings={"work": value})
            self.assertNotEqual(self.cli("plugin", "inspect", str(bad)).returncode, 0, value)

    def test_checkup_says_where_a_plugin_setting_goes(self):
        folder = make_plugin(self.root / "block-kit", "block-kit", steps=("work",),
                             module="def register(registry):\n    registry.add_config_block('block_kit', {'balance': None})\n")
        self.add(folder)
        (self.root / "config.json").write_text('{"balance": {}}', encoding="utf-8")
        self.cwd = self.root
        self.assertIn("block_kit.balance", self.cli("checkup").stdout)


if __name__ == "__main__":
    unittest.main()

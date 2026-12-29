import json
import unittest

from ops_core.core.config import ConfigError, load_config, normalize_limits
from tests.helpers import TempRoot


class ConfigTest(TempRoot):
    def load(self, **kw):
        return load_config(self.root, cwd=self.cwd, environ={}, **kw)

    def test_the_former_token_names_are_read_as_the_cwt_limit(self):
        self.assertEqual(normalize_limits({"tokens_m": 5}), {"cwt": 5_000_000})
        self.assertEqual(normalize_limits({"tokens_m": 5, "cwt_m": 2}), {"cwt": 2_000_000})   # the new name wins
        (self.root / "ops.json").write_text(json.dumps({"limits": {"tokens_m": 3}}), encoding="utf-8")
        config = self.load()
        self.assertEqual((config.limits()["cwt"], config["old_limit_names"]), (3_000_000, ["limits.tokens_m"]))

    def test_defaults_without_any_file(self):
        c = self.load()
        self.assertEqual(c["timezone"], "UTC")
        self.assertEqual(c.limits(), {"cwt": 100_000_000, "execution_hours": None})
        self.assertEqual(c.limits("daily_limits"), {"cwt": None, "execution_hours": None})
        self.assertEqual(c.sources, [("defaults", None)])

    def test_tokens_in_millions_and_raw(self):
        self.assertEqual(normalize_limits({"tokens_m": 100})["cwt"], 100_000_000)
        self.assertEqual(normalize_limits({"tokens": 5, "tokens_m": 1})["cwt"], 1_000_000)  # tokens_m wins inside one layer
        self.assertEqual(normalize_limits({"tokens": 5})["cwt"], 5)

    def test_server_layers_win_over_workspace_settings(self):
        self.write_settings()
        (self.cwd / "config.json").write_text(json.dumps({"limits": {"cwt": 7}}), encoding="utf-8")
        c = self.load(layers=[("server", {"limits": {"cwt": 11, "execution_hours": 9}})])
        self.assertEqual(c.limits(), {"cwt": 11, "execution_hours": 9})
        self.assertEqual([s[0] for s in c.sources], ["defaults", "legacy settings", "./config.json", "server"])

    def test_ops_json_wins_over_legacy_and_workspace_override(self):
        self.write_settings({"limits": {"cwt": 2}})
        (self.root / "ops.json").write_text(json.dumps({"limits": {"cwt": 5}}), encoding="utf-8")
        (self.cwd / "config.json").write_text(json.dumps({"limits": {"cwt": 3}}), encoding="utf-8")
        self.assertEqual(self.load().limits()["cwt"], 5)

    def test_server_config_file_wins_over_ops_json(self):
        (self.root / "ops.json").write_text(json.dumps({"limits": {"cwt": 5}}), encoding="utf-8")
        server = self.root / "server.json"
        server.write_text(json.dumps({"limits": {"cwt": 9}}), encoding="utf-8")
        self.assertEqual(self.load(config_path=server).limits()["cwt"], 9)

    def test_lists_replace_and_null_unsets(self):
        self.settings["extensions"] = ["a", "b"]
        self.write_settings()
        (self.cwd / "config.json").write_text(json.dumps({"extensions": ["c"], "limits": {"execution_hours": None}}), encoding="utf-8")
        c = self.load()
        self.assertEqual(c["extensions"], ["c"])
        self.assertIsNone(c.limits()["execution_hours"])
        self.assertEqual(c.limits()["cwt"], 100_000_000)

    def test_only_the_current_directory_config_json_is_read(self):
        (self.root / "config.json").write_text(json.dumps({"limits": {"cwt": 1}}), encoding="utf-8")
        self.assertEqual(self.load().limits()["cwt"], 100_000_000)   # the default, not the 1 in <root>/config.json

    def test_broken_json_and_bad_numbers_stop(self):
        (self.cwd / "config.json").write_text("{oops", encoding="utf-8")
        with self.assertRaises(ConfigError):
            self.load()
        (self.cwd / "config.json").write_text(json.dumps({"limits": {"cwt": -1}}), encoding="utf-8")
        with self.assertRaises(ConfigError):
            self.load()
        (self.cwd / "config.json").write_text("[]", encoding="utf-8")
        with self.assertRaises(ConfigError):
            self.load()

    def test_explicit_missing_settings_file_stops(self):
        with self.assertRaises(ConfigError):
            load_config(self.root, config_path=self.root / "nope.json", cwd=self.cwd, environ={})


if __name__ == "__main__":
    unittest.main()

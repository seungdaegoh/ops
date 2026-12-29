"""One configuration loader for every module and plug-in (standard library only).

Layers, later ones win, merged key by key (dicts merge, lists are replaced as a whole, `null` = unset, not unlimited):
  1. built-in DEFAULTS
  2. legacy workspace `release_ops.json`
  3. legacy `config.json` in the current directory
  4. workspace `ops.json` (the user's settings)
  5. injected layers and `--config` / $OPS_CONFIG (server-owned settings win)

Usage is limited in CWT (cost-weighted tokens, extensions/usage_logs/cwt_weights.json), written in millions (`cwt_m: 100`) or
raw (`cwt: 100000000`); inside one layer `cwt_m` wins. There is no separate token limit. The former names `tokens_m` and
`tokens` are still read, as the CWT limit with the same number, so that an old file never loses its limit.
Each layer is normalized to raw CWT *before* merging, so a later `cwt` correctly replaces an earlier `cwt_m`.
A broken JSON file or an invalid number raises ConfigError instead of being ignored, so a typo cannot loosen a limit.
"""
import copy
import json
import math
import os
from pathlib import Path

MILLION = 1_000_000
LIMIT_BLOCKS = ("limits", "daily_limits")      # weekly and daily budgets
LIMIT_KEYS = ("cwt", "execution_hours")
OLD_LIMIT_KEYS = ("tokens_m", "tokens")

DEFAULTS = {
    "timezone": "UTC",
    "policy_version": "default",
    "mode": "autonomous",
    "limits": {"cwt": 100 * MILLION, "execution_hours": None},
    "daily_limits": {"cwt": None, "execution_hours": None},
    "run_limits": {"execution_hours": None},   # one autonomous work, from its last start or resume
    "reset": {"day": "Monday", "time": "00:00"},
    "fixed_zones": {},
    "state_dir": None,
    "extensions": [],
    "max_rounds": 3,             # failed checks that end one work; fixed when the work starts
    "entry_points": False,       # true: also load plug-ins installed with an entry point in group ops_core.extensions
    "user_time": {},
}


class ConfigError(ValueError):
    pass


def _number(value, name):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ConfigError("%s must be a non-negative number or null, got %r" % (name, value))
    return value


def normalize_limits(limits):
    """A copy of `limits` with the usage limit as raw `cwt`; only keys that are present are returned."""
    if limits is None:
        return {}
    if not isinstance(limits, dict):
        raise ConfigError("limits must be a JSON object")
    out = {k: v for k, v in limits.items() if k not in ("cwt_m",) + OLD_LIMIT_KEYS}
    for name in ("cwt_m", "cwt") + OLD_LIMIT_KEYS:          # the first one present wins
        if name in limits:
            value = _number(limits[name], "limits." + name)
            if value is not None and name.endswith("_m"):
                value = int(round(value * MILLION))
            out["cwt"] = value
            break
    if "execution_hours" in limits:
        out["execution_hours"] = _number(limits["execution_hours"], "limits.execution_hours")
    return out


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def old_limit_names(layer):
    """The former token-limit names a settings layer still uses."""
    return ["%s.%s" % (block, name) for block in LIMIT_BLOCKS for name in OLD_LIMIT_KEYS
            if isinstance(layer.get(block), dict) and name in layer[block] and not {"cwt", "cwt_m"} & set(layer[block])]


def _normalized(layer):
    layer = dict(layer)
    for block in LIMIT_BLOCKS:
        if block in layer:
            layer[block] = normalize_limits(layer[block])
    return layer


def read_json_object(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfigError("%s is not valid JSON: %s" % (path, e))
    if not isinstance(data, dict):
        raise ConfigError("%s must be a JSON object" % path)
    return data


class Config:
    """The merged settings plus where each layer came from (`sources`: list of (label, path or None))."""

    def __init__(self, data, sources):
        self.data = data
        self.sources = sources

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    def limits(self, block="limits"):
        return {k: self.data.get(block, {}).get(k) for k in LIMIT_KEYS}


def load_config(root, config_path=None, layers=(), cwd=None, environ=None):
    """Load user settings first and server-injected settings last.

    `layers` are trusted injected layers. `config_path` and OPS_CONFIG
    are also trusted server-owned overlays and therefore cannot be overridden
    by a workspace file.
    """
    environ = os.environ if environ is None else environ
    data = copy.deepcopy(DEFAULTS)
    old = []

    def layered(layer):
        old.extend(old_limit_names(layer))
        return _normalized(layer)

    sources = [("defaults", None)]
    root = Path(root)
    legacy = root / "release_ops.json"
    modern = root / "ops.json"
    if legacy.is_file():
        data = deep_merge(data, layered(read_json_object(legacy)))
        sources.append(("legacy settings", legacy.resolve()))
    local = Path(cwd if cwd is not None else Path.cwd()) / "config.json"
    if local.is_file():
        data = deep_merge(data, layered(read_json_object(local)))
        sources.append(("./config.json", local.resolve()))
    if modern.is_file():
        data = deep_merge(data, layered(read_json_object(modern)))
        sources.append(("ops.json", modern.resolve()))
    for label, layer in layers:
        data = deep_merge(data, layered(layer))
        sources.append((label, None))
    chosen = config_path or environ.get("OPS_CONFIG")
    if chosen:
        server_path = Path(chosen)
        if not server_path.is_file():
            raise ConfigError("settings file not found: %s" % server_path)
        if not any(path == server_path.resolve() for _, path in sources if path):
            data = deep_merge(data, layered(read_json_object(server_path)))
            sources.append(("server settings", server_path.resolve()))
    data["limits"] = normalize_limits(data.get("limits"))
    data["daily_limits"] = normalize_limits(data.get("daily_limits"))
    run = data.get("run_limits")
    if not isinstance(run, dict) or set(run) - {"execution_hours"}:
        raise ConfigError("run_limits takes only execution_hours")
    _number(run.get("execution_hours"), "run_limits.execution_hours")
    rounds = data.get("max_rounds")
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 1:
        raise ConfigError("max_rounds must be a whole number of 1 or more, got %r" % (rounds,))
    data["old_limit_names"] = sorted(set(old))
    return Config(data, sources)

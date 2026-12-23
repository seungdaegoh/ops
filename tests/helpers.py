import json
import os
import site
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from ops_core.core.config import load_config
from ops_core.core.context import Context
from ops_core.ext.registry import Registry


def subprocess_pythonpath(source):
    """Keep subprocess tests isolated while allowing the user's tzdata installation."""
    return os.pathsep.join((str(source), site.getusersitepackages()))

TZ = "+09:00"
# A weekly reset on Sunday 06:00 in a fixed-offset zone: the same shape as a non-default deployment.
SETTINGS = {"timezone": "Asia/Seoul", "policy_version": "t1", "reset": {"day": "Sunday", "time": "06:00"},
            "limits": {"tokens_m": 100, "execution_hours": 50}}


def at(text):
    return datetime.fromisoformat(text)


class TempRoot(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.cwd = self.root / "cwd"          # no config.json here unless a test writes one
        self.cwd.mkdir()
        self.settings = dict(SETTINGS)

    def write_settings(self, data=None):
        (self.root / "release_ops.json").write_text(json.dumps(data or self.settings), encoding="utf-8")

    def ctx(self, now="2026-11-29T10:00:00" + TZ, layers=()):
        self.write_settings()
        config = load_config(self.root, layers=layers, cwd=self.cwd, environ={})
        return Context.create(self.root, config=config, now=at(now), environ={})

    def registry(self):
        return Registry()


def make_plugin(folder, name, module="", roles=(), steps=("*",), points=(), **extra):
    """A plugin folder: plugin.json, one module and one SKILL.md for each role."""
    folder = Path(folder)
    package = folder / "src" / ("ext_" + name.replace("-", "_"))
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text(module or "def register(registry):\n    pass\n", encoding="utf-8")
    declared = {}
    for role in roles:
        path = folder / "skills" / ("%s-%s" % (role, name)) / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("---\nname: %s-%s\ndescription: d\n---\nMETHOD %s of %s\n" % (role, name, role, name), encoding="utf-8")
        declared[role] = "skills/%s-%s" % (role, name)
    data = {"name": name, "version": "0.1.0", "api_version": 1, "module": {"name": package.name, "path": "src"}, "code": ["src"],
            "skills": declared, "steps": list(steps), "points": list(points)}
    (folder / "plugin.json").write_text(json.dumps(dict(data, **extra)), encoding="utf-8")
    return folder

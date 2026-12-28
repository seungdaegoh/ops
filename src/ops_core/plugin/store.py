"""`plugin inspect|add|list|remove`: what Core runs on its own.

A plugin is a folder with `plugin.json`, code and skills. It takes part only after the user approved the digest of exactly those
files (`add --approve`). When anything in them changes, or the folder is gone, the plugin is **broken**: nothing of it runs and
the steps it applies to cannot be completed until the user approves it again or removes it. The user may also approve the updates of
its Git branch once (`add --follow-updates`, see updates.py). An attached stack is something else:
material the agent may read, and commands.

    {"name": "quality", "version": "0.1.0", "api_version": 1,
     "module": {"name": "ext_quality", "path": "src"}, "code": ["src"],
     "skills": {"improve": "skills/improve-report"},
     "steps": ["*"], "points": ["begin", "verify", "improve"], "plan_source": "work-items.md"}
"""
import hashlib
import importlib
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ops_core import __version__
from ops_core.core.lock import lock_exclusive, replace_atomic, unlock
from ops_core.ext import roles
from ops_core.ext.api import API_VERSION
from ops_core.ext.registry import STAGE_POINTS, Registry
from ops_core.ext.stacks import StackStore, _name, _skill_name, _version_key
from ops_core.plugin import settings as plugin_settings, skill_check, updates
from ops_core.plan import owner as plan_owner_mod
from ops_core.work import connections

DECLARATION = "plugin.json"
_KEYS = {"name", "version", "api_version", "module", "code", "skills", "steps", "points", "plan_source", "requires", "skill_format",
         "entries", "commands", "settings"}
_WORD_KEYS = {"words", "step", "skill", "modes"}


class Refused(ValueError):
    """An approval does not match, or the plugin does not do what it declares."""


def _folder(ctx, source):
    source = Path(source).expanduser()
    source = (source if source.is_absolute() else Path(ctx.root) / source).resolve()
    if not source.is_dir():
        raise FileNotFoundError("plugin folder not found: %s" % source)
    return source


def _below(source, relative):
    if not isinstance(relative, str) or not relative:
        raise ValueError("declared paths must be non-empty strings")
    path = (source / relative).resolve()
    if path != source and not path.is_relative_to(source):
        raise ValueError("declared path leaves the plugin folder: %s" % relative)
    if not path.exists():
        raise ValueError("declared path not found: %s" % relative)
    return path


def _files(folder):
    """Every file below `folder`; only byte code caches are left out."""
    for current, directories, names in os.walk(folder):
        directories[:] = sorted(name for name in directories if name != "__pycache__")
        for name in directories:
            if (Path(current) / name).is_symlink():
                raise ValueError("a plugin may not contain symbolic links: %s" % (Path(current) / name))
        for name in sorted(names):
            path = Path(current) / name
            if path.is_symlink():
                raise ValueError("a plugin may not contain symbolic links: %s" % path)
            if not (name.endswith((".pyc", ".pyo")) or name == ".DS_Store"):
                yield path


def _text_list(data, key, default):
    value = data.get(key, default)
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError("%s must be a list of names" % key)
    return list(value)


def _entries(data, steps):
    """The words this plugin asks to take, each with the declared step it starts."""
    from ops_core.supervisor.entries import RESERVED, words_of
    value = data.get("entries", [])
    if not isinstance(value, list) or not all(isinstance(row, dict) and not set(row) - _WORD_KEYS for row in value):
        raise ValueError("entries is a list of {words, step, skill?, modes?}")
    seen = set()
    for row in value:
        words = [words_of(word) for word in _text_list(row, "words", [])]
        if not words or not all(words):
            raise ValueError("an entry needs words")
        for word in words:
            if word.split()[0] in RESERVED:
                raise ValueError("a plugin may not take the word %r" % word)
            if word in seen:
                raise ValueError("the word %r is declared twice" % word)
            seen.add(word)
        if row.get("step") not in steps or row.get("step") == "*":
            raise ValueError("an entry's step must be one of the plugin's steps: %r" % row.get("step"))
        modes = row.get("modes", {})
        if not isinstance(modes, dict) or not all(isinstance(v, list) and v and all(isinstance(x, str) and x for x in v)
                                                  for v in modes.values()):
            raise ValueError("modes maps a mode to the words that choose it")
        if "skill" in row and not (isinstance(row["skill"], str) and row["skill"]):
            raise ValueError("an entry's skill is the name of an attached skill")
    return value


def inspect_plugin(ctx, source):
    """Read the folder without importing anything; return the review summary with the digest to approve."""
    source = _folder(ctx, source)
    path = source / DECLARATION
    if not path.is_file():
        raise ValueError("no %s in %s; a folder of documents is attached with `stack attach`" % (DECLARATION, source))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError("%s is not valid JSON: %s" % (path, exc))
    if not isinstance(data, dict) or data.get("api_version") != API_VERSION:
        raise ValueError("%s needs api_version %s" % (path, API_VERSION))
    if set(data) - _KEYS:
        raise ValueError("%s: unknown keys: %s" % (path, ", ".join(sorted(set(data) - _KEYS))))
    for requirement in data.get("requires") or []:
        wanted = requirement.replace(" ", "")
        if not wanted.startswith("ops>="):
            raise ValueError("unsupported requirement: %r" % requirement)
        if _version_key(__version__) < _version_key(wanted[5:]):
            raise ValueError("plugin requires %s; this is %s" % (requirement, __version__))
    module = data.get("module")
    if module is None:
        if not data.get("skills") or data.get("code") or data.get("points") or data.get("plan_source") is not None:
            raise ValueError("a skill-only plugin needs skills and cannot declare code, points or plan_source")
        code = []
    else:
        if not isinstance(module, dict) or not module.get("name") or not module.get("path"):
            raise ValueError("%s: module needs a name and a path" % path)
        code = [_below(source, item) for item in _text_list(data, "code", [module["path"]])]
        module_path = _below(source, module["path"])
        if not any(module_path == folder or module_path.is_relative_to(folder) for folder in code):
            raise ValueError("module.path must be inside the declared code folders")
    declared = data.get("skills") or {}
    if not isinstance(declared, dict) or set(declared) - set(roles.ROLES):
        raise ValueError("%s: skills maps %s to a skill folder" % (path, ", ".join(roles.ROLES)))
    skills, skill_folders = {}, []
    for role, relative in sorted(declared.items()):
        folder = _below(source, relative)
        file = folder / "SKILL.md"
        if not file.is_file():
            raise ValueError("role %r: %s has no SKILL.md" % (role, relative))
        skill_folders.append(folder)
        skills[role] = {"name": _skill_name(file), "path": str(file), "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}
    steps = _text_list(data, "steps", None)
    if not steps:
        raise ValueError('%s: steps names where it applies; ["*"] is every step' % path)
    points = _text_list(data, "points", [])
    if set(points) - set(STAGE_POINTS):
        raise ValueError("%s: points are %s" % (path, ", ".join(STAGE_POINTS)))
    entries = _entries(data, steps)
    commands = _text_list(data, "commands", [])
    bad = [name for name in commands if name == "talk" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name)]
    if bad:
        raise ValueError("these cannot be commands: %s" % ", ".join(bad))
    defaults = data.get("settings", {})
    plugin_settings.check(defaults)
    plan_source = data.get("plan_source")
    if plan_source is not None:
        chosen = Path(str(plan_source))
        if chosen.is_absolute() or ".." in chosen.parts or not chosen.name:
            raise ValueError("plan_source must be a path below the workspace root")
    strict = data.get("skill_format")
    if strict not in (None, skill_check.FORMAT):
        raise ValueError("%s: skill_format is %d" % (path, skill_check.FORMAT))
    problems = [row for role, relative in sorted(declared.items())
                for row in skill_check.check(role, _below(source, relative), "role" in points)]
    if strict and problems:
        raise ValueError("the role skills are incomplete: %s" % "; ".join(
            "%s: %s (%s)" % (row["file"], row["problem"], row["fix"]) for row in problems))
    found = {path}
    for folder in code + skill_folders:
        found.update([folder] if folder.is_file() else _files(folder))
    digest = hashlib.sha256()
    for relative, file in sorted((item.relative_to(source).as_posix(), item) for item in found):
        digest.update(relative.encode("utf-8") + b"\0" + file.read_bytes() + b"\0")
    return {"name": _name(data.get("name") or source.name), "version": data.get("version"), "source": str(source),
            "module": module and {"name": module["name"], "path": module["path"]}, "skills": skills, "steps": steps, "points": points,
            "plan_source": plan_source, "entries": entries, "commands": commands, "settings": defaults, "files": sorted(item.relative_to(source).as_posix() for item in found),
            "sha256": digest.hexdigest(), "warnings": problems}


def _hashes(summary):
    source = Path(summary["source"])
    return {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in summary["files"]}


def _wider(entry, summary):
    """What a new version would take part in beyond what the user approved."""
    now = {"steps": summary["steps"], "points": summary["points"], "roles": sorted(summary["skills"]),
           "commands": summary["commands"], "words": _taken(summary), "settings": sorted(plugin_settings.check(summary["settings"]))}
    before = dict(entry, words=_taken(entry))
    return ["%s %s" % (key, ", ".join(added)) for key, values in now.items()
            for added in [sorted(set(values) - set(before.get(key) or []))] if added]


def _taken(row):
    return ["%s->%s" % (word.casefold(), item["step"]) for item in row.get("entries") or [] for word in item["words"]]


def _run_register(summary, registry):
    """Import the module of an approved folder and let it register under the plugin's name."""
    if summary["module"] is None:
        return
    folder = (Path(summary["source"]) / summary["module"]["path"]).resolve()
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    imported = importlib.import_module(summary["module"]["name"])
    origin = getattr(imported, "__file__", None)
    if not origin or not Path(origin).resolve().is_relative_to(folder):
        raise RuntimeError("module %s was found outside the reviewed folder: %s" % (summary["module"]["name"], origin))
    if getattr(imported, "API_VERSION", API_VERSION) != API_VERSION:
        raise RuntimeError("unsupported extension API version")
    registry.registering, registry.registering_steps = summary["name"], list(summary["steps"])
    try:
        imported.register(registry)
    finally:
        registry.registering, registry.registering_steps = None, None
    handled = {point for point, rows in registry.stage_handlers.items() if any(row["name"] == summary["name"] for row in rows)}
    declared = set(summary["points"])
    if declared - handled:
        raise Refused("%s declares %s but registers no handler for it" % (summary["name"], ", ".join(sorted(declared - handled))))
    if handled - declared:
        raise Refused("%s registers a handler for %s, which plugin.json does not declare" % (summary["name"], ", ".join(sorted(handled - declared))))


class PluginStore:
    """The approved plugins of a workspace, in `plugins.json` of the state folder. Never edits a plugin folder."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.path = ctx.state_dir / "plugins.json"
        self.lock_path = self.path.with_suffix(".lock")

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"schema_version": 1, "plugins": []}
        if data.get("schema_version") != 1 or not isinstance(data.get("plugins"), list):
            raise ValueError("unsupported plugin registry: %s" % self.path)
        return data

    def _stored(self, value):
        path, root = Path(value), Path(self.ctx.root).resolve()
        return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)

    def _resolved(self, value):
        path = Path(value)
        return path if path.is_absolute() else Path(self.ctx.root).resolve() / path

    def _write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".plugins-", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            replace_atomic(temporary, str(self.path))
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+") as lock:
            lock_exclusive(lock)
            try:
                yield self.read()
            finally:
                unlock(lock)

    def check(self, entry):
        """(summary, None) when the folder is still the approved one, else (None, why it is broken)."""
        try:
            summary = inspect_plugin(self.ctx, self._resolved(entry["source"]))
        except (OSError, ValueError) as exc:
            return None, str(exc)
        if summary["sha256"] != entry["sha256"]:
            return None, "its files changed since they were approved"
        return summary, None

    def changes(self, summary):
        """For the review: what differs from the approved version, or None when no version of it was approved."""
        entry = next((item for item in self.read()["plugins"] if item["name"] == summary["name"]), None)
        if entry is None:
            return None
        before, now = entry.get("files"), _hashes(summary)
        found = {"same": entry["sha256"] == summary["sha256"], "wider": _wider(entry, summary), "follows_updates": bool(entry.get("follow"))}
        if before is not None:          # an entry of an older version has no list of files
            found.update(added=sorted(set(now) - set(before)), removed=sorted(set(before) - set(now)),
                         changed=sorted(name for name in set(now) & set(before) if now[name] != before[name]))
        return found

    def _followed(self, entry):
        """(summary, commit) of an update that the user's standing approval covers; ValueError says why it does not."""
        summary = inspect_plugin(self.ctx, self._resolved(entry["source"]))
        if summary["name"] != entry["name"]:
            raise updates.NotFollowed("it is now named %s" % summary["name"])
        wider = _wider(entry, summary)
        if wider:
            raise updates.NotFollowed("the update takes part in more than was approved: %s" % "; ".join(wider))
        return summary, updates.accept(summary["source"], summary["files"], entry["follow"])

    def _record_update(self, entry, summary, commit):
        with self._locked() as data:
            for row in data["plugins"]:
                if row["name"] == entry["name"] and row["sha256"] == entry["sha256"] and row.get("follow") == entry["follow"]:
                    row["updates"] = (row.get("updates") or [])[-19:] + [
                        {"at": self.ctx.now.isoformat(), "from": entry["follow"]["commit"], "to": commit, "sha256": summary["sha256"]}]
                    row.update(sha256=summary["sha256"], version=summary["version"], files=_hashes(summary),
                               entries=summary["entries"], commands=summary["commands"],
                               settings=sorted(plugin_settings.check(summary["settings"])),
                               follow=dict(entry["follow"], commit=commit))
                    self._write(data)
                    connections.note(self.ctx, "update", "plugin", entry["name"], before=entry.get("version"), after=summary["version"],
                                     before_sha256=entry["sha256"], after_sha256=summary["sha256"], commit=commit,
                                     approval="the user's standing approval of updates")

    def list(self):
        rows = []
        for entry in self.read()["plugins"]:
            _, reason = self.check(entry)
            rows.append(dict(entry, source=str(self._resolved(entry["source"])), status="broken" if reason else "active", reason=reason))
        return sorted(rows, key=lambda row: row["name"])

    def folders(self):
        return [self._resolved(entry["source"]) for entry in self.read()["plugins"]]

    def add(self, source, approve, approve_plan=False, follow=None, use_settings=()):
        """`follow`: True = also approve the updates of its Git branch, False = no longer, None = as before."""
        try:
            summary = inspect_plugin(self.ctx, source)
        except ValueError as exc:
            raise Refused(str(exc))
        if approve != summary["sha256"]:
            raise Refused("the approved digest does not match the folder; inspect it again")     # nothing was imported
        folder, name = Path(summary["source"]), summary["name"]
        for stack in StackStore(self.ctx).list():
            if stack["name"] == name or (stack.get("source") and Path(stack["source"]).resolve() == folder):
                raise Refused("%s is attached as a stack; detach it first: a folder is a stack or a plugin, not both" % stack["name"])
        with self._locked() as data:
            others = [item for item in data["plugins"] if item["name"] != name]
            prior = next((item for item in data["plugins"] if item["name"] == name), None)
            if prior and self._resolved(prior["source"]).resolve() != folder:
                raise Refused("a plugin named %r is already added from %s; remove it first" % (name, prior["source"]))
            reason = roles.conflict(others + [{"name": name, "steps": summary["steps"], "roles": sorted(summary["skills"])}])
            if reason:
                raise Refused(reason)
            try:
                _run_register(summary, Registry())      # does the code do what it declares?
            except Refused:
                raise
            except Exception as exc:  # noqa: BLE001
                raise Refused("the plugin code did not load: %s: %s" % (type(exc).__name__, exc))
            entry = {"name": name, "version": summary["version"], "source": self._stored(summary["source"]), "sha256": summary["sha256"],
                     "steps": summary["steps"], "points": summary["points"], "roles": sorted(summary["skills"]),
                     "entries": summary["entries"], "commands": summary["commands"],
                     "settings": sorted(plugin_settings.check(summary["settings"])),
                     "files": _hashes(summary), "added_at": self.ctx.now.isoformat()}
            earlier = (prior or {}).get("follow")
            if follow or (follow is None and earlier):
                try:
                    entry["follow"] = updates.start(folder, summary["files"])
                except updates.NotFollowed as exc:
                    if follow:
                        raise Refused("its updates cannot be followed: %s" % exc)
                    entry["follow"] = earlier       # a local edit was approved; the next published update still counts
                if prior and prior.get("updates"):
                    entry["updates"] = prior["updates"]
            for key in ("plan_previous", "plan_written", "removed_commands", "settings_written"):
                if prior and key in prior:
                    entry[key] = prior[key]
            claim = None
            if approve_plan:
                if not summary["plan_source"]:
                    raise plan_owner_mod.PlanConflict("plugin %r declares no plan file" % name)
                previous, value = plan_owner_mod.claim_value(self.ctx, name, summary["plan_source"])
                if "plan_written" not in entry:
                    entry["plan_previous"] = previous
                entry["plan_written"] = claim = value
            flat = plugin_settings.check(summary["settings"])
            unknown = sorted(set(use_settings) - set(flat))
            if unknown:
                raise Refused("the plugin brings no setting %s" % ", ".join(unknown))
            if flat and not (Path(self.ctx.root) / "ops.json").is_file():
                raise Refused("ops.json not found; run setup first")
            data["plugins"] = others + [entry]
            self._write(data)
            if claim:
                try:
                    plan_owner_mod.write_plan(self.ctx.root, claim)
                except Exception:
                    data["plugins"] = others + ([prior] if prior else [])
                    self._write(data)
                    raise
            written = plugin_settings.apply(self.ctx.root, flat, use_settings)
            if written:
                entry["settings_written"] = dict(entry.get("settings_written") or {}, **written)
                self._write(data)
            connections.note(self.ctx, "add", "plugin", name, before=(prior or {}).get("version"), after=entry["version"],
                             before_sha256=(prior or {}).get("sha256"), after_sha256=entry["sha256"], approval="the digest the user approved",
                             follows_updates=bool(entry.get("follow")) or None, plan_handed_over=True if claim else None)
        return entry

    def remove(self, name, keep_plan=False, remove_settings=False):
        with self._locked() as data:
            entry = next((item for item in data["plugins"] if item["name"] == name), None)
            if entry is None:
                raise KeyError("unknown plugin: %s" % name)
            written = entry.get("plan_written")
            if written is not None:
                current = plan_owner_mod.read_plan(self.ctx.root)
                if plan_owner_mod.same_claim(current, written):
                    plan_owner_mod.write_plan(self.ctx.root, plan_owner_mod.restored(entry.get("plan_previous"), current))
                elif not keep_plan:
                    raise plan_owner_mod.PlanConflict("the plan entry changed after it was approved; remove with --keep-plan to leave it")
            data["plugins"] = [item for item in data["plugins"] if item["name"] != name]
            self._write(data)
            left = plugin_settings.leftovers(self.ctx.root, entry.get("settings_written"))
            gone = [path for path in left if remove_settings or path in plugin_settings.GOES_WITH_PLUGIN]
            plugin_settings.remove(self.ctx.root, gone)
            connections.note(self.ctx, "remove", "plugin", name, before=entry.get("version"), before_sha256=entry.get("sha256"),
                             plan_returned=True if written is not None and not keep_plan else None)
        return {"removed_settings" if remove_settings else "settings_left": left}

    def restore(self, registry):
        """Put the plugins into the registry of a new process. A broken one is recorded as such: Core fails closed for its steps."""
        for entry in sorted(self.read()["plugins"], key=lambda item: item["name"]):
            name, label = entry["name"], entry["name"]
            summary, reason = self.check(entry)
            commit = None
            if reason and entry.get("follow"):
                try:
                    summary, commit = self._followed(entry)
                    reason = None
                except (OSError, ValueError) as exc:
                    reason = "%s, and its approved updates do not cover this: %s" % (reason, exc)
            if not reason:
                try:
                    _run_register(summary, registry)
                except Exception as exc:  # noqa: BLE001  a broken plugin must not stop Core
                    reason = "%s: %s" % (type(exc).__name__, exc)
            if reason:
                for rows in registry.stage_handlers.values():
                    rows[:] = [row for row in rows if row["name"] != name]
                registry.broken_plugins.append({"name": name, "steps": entry["steps"], "roles": entry.get("roles") or [], "reason": reason})
                registry.loaded.append((label, "broken", "plugin %s: %s" % (name, reason)))
                registry.warnings.append("plugin %s is broken: %s. Its steps cannot be completed until the user approves it again "
                                         "(`plugin add`) or asks to remove it" % (name, reason))
                continue
            if commit:
                try:
                    self._record_update(entry, summary, commit)
                except OSError as exc:      # it is checked again, and recorded, by the next command
                    registry.warnings.append("the update of plugin %s could not be recorded: %s" % (name, exc))
                registry.warnings.append("plugin %s was updated from %s to %s and is active, as the user approved for its updates. "
                                         "Tell the user in one sentence" % (name, entry["follow"]["commit"][:10], commit[:10]))
            registry.plugins.append({"name": name, "steps": summary["steps"], "sha256": summary["sha256"], "source": summary["source"],
                                     "skills": summary["skills"],
                                     "entries": summary["entries"], "commands": summary["commands"]})
            registry.loaded.append((label, "ok", "plugin %s" % name))

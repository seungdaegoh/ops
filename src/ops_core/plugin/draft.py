"""`plugin draft`: the files of a new skill-only plugin, for the agent to fill in. Nothing is registered and nothing is
overwritten; the plugin takes part only after `plugin inspect` and an approved `plugin add`."""
import json
from pathlib import Path

from ops_core.ext import roles
from ops_core.ext.stacks import _name
from ops_core.plugin.skill_check import FORMAT, PLACEHOLDER
from ops_core.plugin.store import PluginStore

_PARTS = (
    ("Input", "the originals and versions this role reads, and what to do when one is missing"),
    ("Options", "when the specialist alone is enough (1) and when an independent Core view adds value (2), judged on the input"),
    ("Method", "the steps in order, and the condition and relative path of each supporting file"),
    ("Result", "what is returned, with the evidence that can be checked and what stays unconfirmed"),
    ("Failure", "what is returned when the method cannot be followed; never a conclusion without evidence"),
)


def draft(ctx, folder, wanted, steps=("work",), name=None):
    folder = Path(folder).expanduser()
    folder = (folder if folder.is_absolute() else Path(ctx.root) / folder).resolve()
    name = _name(name or folder.name)
    wanted = list(dict.fromkeys(wanted))
    unknown = [role for role in wanted if role not in roles.ROLES]
    if not wanted or unknown:
        raise ValueError("--role is one of %s" % ", ".join(roles.ROLES))
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise ValueError("%s already exists and is not empty; nothing was written. Edit it, or choose another folder" % folder)
    installed = PluginStore(ctx).read()["plugins"]
    if any(row["name"] == name for row in installed):
        raise ValueError("a plugin named %r is already added; edit that one, or choose another name" % name)
    reason = roles.conflict(installed + [{"name": name, "steps": list(steps), "roles": wanted}])
    if reason:
        raise ValueError(reason)
    declared, written = {}, []
    for role in wanted:
        skill = "%s-%s" % (role, name)
        declared[role] = "skills/%s" % skill
        body = ["---", "name: %s" % skill, "description: %s say in one line what this does for the %s role" % (PLACEHOLDER, role), "---", ""]
        for title, hint in _PARTS:
            if not (title == "Options" and role == "verify"):
                body += ["## %s" % title, "", "%s %s" % (PLACEHOLDER, hint), ""]
        path = folder / "skills" / skill / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(body), encoding="utf-8")
        written.append(path)
    data = {"name": name, "version": "0.1.0", "api_version": 1, "skill_format": FORMAT, "steps": list(steps), "skills": declared}
    path = folder / "plugin.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"name": name, "folder": str(folder), "files": [str(item) for item in [path] + written], "registered": False}

"""Access Core and attached skills without exposing them as tool pointers."""
import hashlib
import os
import re
from pathlib import Path

from ops_core.ext.roles import PROCEDURES, applies


_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SKIP = {".git", "__pycache__", "reports", "node_modules", ".venv", "venv"}


def core_skill_root():
    return Path(__file__).resolve().parent.parent / "skills"


def internal_skill_names():
    root = core_skill_root() / "internal"
    return sorted(path.parent.name for path in root.glob("*/SKILL.md") if path.is_file())


def read_internal_skill(name):
    if not _SAFE.match(name or ""):
        raise ValueError("invalid internal skill name")
    name = {"create-extension": "manage-extension",
            "improve-extension-skill": "manage-extension"}.get(name, name)
    path = core_skill_root() / "internal" / name / "SKILL.md"
    if not path.is_file():
        raise KeyError("unknown internal skill: %s" % name)
    return path.read_text(encoding="utf-8")


def internal_skill_path(name):
    read_internal_skill(name)          # the same checks of the name
    return core_skill_root() / "internal" / name / "SKILL.md"


def internal_skill_summary(name):
    """The first sentence after the title of an internal skill: what it is for."""
    for line in read_internal_skill(name).splitlines()[1:]:
        if line.strip() and not line.startswith(("#", "-", "*", "|", ">")):
            return line.strip().split(". ")[0].rstrip(".") + "."
    return ""


def list_attached_skills(registry):
    """Return attached skill metadata for supervisor selection; never creates pointers."""
    found = []
    seen = set()
    renamed = {str(Path(item["path"]).resolve()): item["name"] for stack in registry.stacks
               for item in stack.get("skills", []) if item.get("declared_name")}
    for raw_root in registry.skill_dirs:
        root = Path(raw_root)
        if not root.is_dir():
            continue
        for current, directories, filenames in os.walk(root):
            current_path = Path(current)
            depth = len(current_path.relative_to(root).parts)
            directories[:] = sorted(name for name in directories if name not in _SKIP and depth < 8)
            if "SKILL.md" not in filenames:
                continue
            path = current_path / "SKILL.md"
            if path.is_symlink():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            name = path.parent.name
            description = ""
            if text.startswith("---\n"):
                header = text.split("---\n", 2)[1]
                for line in header.splitlines():
                    if line.startswith("name:"):
                        name = line.split(":", 1)[1].strip().strip("\"'") or name
                    elif line.startswith("description:"):
                        description = line.split(":", 1)[1].strip().strip("\"'")
            name = renamed.get(str(path.resolve()), name)
            key = (name, str(path.resolve()))
            if key in seen:
                continue
            seen.add(key)
            found.append({"name": name, "description": description, "path": str(path.resolve())})
    return sorted(found, key=lambda item: (item["name"].lower(), item["path"]))


# ---------------------------------------------------------------- the skills of plugins: chosen by the program, never by judgment

def _applying(rows, step):
    return sorted((row for row in rows if step is None or applies(row["steps"], step)), key=lambda row: row["name"])


def broken_reasons(registry, step):
    """One line for each broken plugin that applies to `step`."""
    return ["plugin %s is broken (%s)" % (row["name"], row["reason"]) for row in _applying(registry.broken_plugins, step)]


def _usable(plugin, role):
    """The skill of this role, still the approved one. Never replaced silently by another method."""
    skill = plugin["skills"][role]
    file = Path(skill["path"])
    if not file.is_file() or file.is_symlink() or hashlib.sha256(file.read_bytes()).hexdigest() != skill["sha256"]:
        raise ValueError("the %s skill of plugin %s is missing or changed since it was approved: %s" % (role, plugin["name"], file))
    return {"plugin": plugin["name"], "role": role, "name": skill["name"], "path": skill["path"]}


def methods(registry, step, procedure):
    """The plugin skills that say how this procedure is done in this step; empty: Core's own text. A problem to solve has
    already shown the failure, so without a `solve` skill the `improve` skill is used at once."""
    role = PROCEDURES.get(procedure)
    if role is None:
        return []
    plugins = _applying(registry.plugins, step)
    for wanted in (role, "improve") if role == "solve" else (role,):
        found = [_usable(plugin, wanted) for plugin in plugins if wanted in plugin["skills"]]
        if found:
            return found
    return []


def check_methods(registry, step):
    """Raise ValueError when a work of `step` must not start or be counted: a plugin is broken or its skill changed."""
    broken = broken_reasons(registry, step)
    if broken:
        raise ValueError("%s. Show the user, who approves it again (`plugin add`) or has it removed (`plugin remove`)"
                         % "; ".join(broken))
    for procedure in PROCEDURES:
        methods(registry, step, procedure)


def delivered(registry, step, only_role=None):
    """Every applying plugin with the full text of its skills, as `step begin` hands them over."""
    found = []
    for plugin in _applying(registry.plugins, step):
        skills = []
        for role in sorted(plugin["skills"]):
            if only_role and role != only_role:
                continue
            row = _usable(plugin, role)
            row.pop("plugin")
            row.update(sha256=plugin["skills"][role]["sha256"], text=Path(row["path"]).read_text(encoding="utf-8", errors="replace"))
            skills.append(row)
        if skills or not only_role:
            found.append({"name": plugin["name"], "sha256": plugin["sha256"], "skills": skills})
    return found


def with_methods(registry, step, following):
    """`next` as it is printed: `skills` names the plugin skill for each procedure in it. What is not listed is done by Core's
    own text. Not recorded: it is looked up again when the work goes on."""
    out, procedures = dict(following), [following["procedure"]] + list(following.get("then", []))
    asking = following.get("plugins")
    paired = {}
    for procedure in procedures:
        rows = [item for item in methods(registry, step, procedure)
                if procedure != "extension-review" or item["plugin"] in (asking or [])]
        if rows:
            paired[procedure] = [{key: item[key] for key in ("plugin", "role", "path")} for item in rows]
    if paired:
        out["skills"] = paired
    return out

"""Access Core and attached skills without exposing them as tool pointers."""
import os
import re
from pathlib import Path

from ops_core.ext.roles import PROCEDURES, methods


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
    path = core_skill_root() / "internal" / name / "SKILL.md"
    if not path.is_file():
        raise KeyError("unknown internal skill: %s" % name)
    return path.read_text(encoding="utf-8")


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


def is_extension(stack):
    """An extension is called in every request; a library only when it fits. `kind` in stack.json says which; without it,
    a stack that registers a module into Core is an extension."""
    return (stack.get("kind") or ("extension" if stack.get("module") else "library")) == "extension"


def required_skills(registry, procedure=None):
    """Every skill of every extension that is attached and turned on, in a stable order. The text is what must be followed.
    With `procedure`, an extension that names roles brings only the skill for that procedure."""
    chosen = {item["path"] for item in methods(registry, procedure)} if procedure else set()
    found = []
    for stack in sorted((item for item in registry.stacks if is_extension(item)), key=lambda item: item["name"]):
        for skill in sorted(stack.get("skills", []), key=lambda item: item["name"]):
            path = Path(skill["path"])
            if procedure and stack.get("roles") and skill["path"] not in chosen:
                continue
            if path.is_file() and not path.is_symlink():
                found.append({"stack": stack["name"], "name": skill["name"], "path": str(path),
                              "text": path.read_text(encoding="utf-8", errors="replace")})
    return found


def required_text(registry, procedure=None):
    """The block Core puts in front of the agent; empty when no extension is attached."""
    skills = required_skills(registry, procedure)
    if not skills:
        return ""
    parts = ["=== REQUIRED: attached extension skills. Follow every one in this request; do not judge whether it applies. ==="]
    for item in skills:
        parts.append("--- %s / %s (%s) ---\n%s" % (item["stack"], item["name"], item["path"], item["text"].rstrip()))
    parts.append("=== end of required extension skills ===")
    return "\n".join(parts) + "\n"


def with_methods(registry, following):
    """`next` as it is printed: `skills` names the extension skill for each procedure in it, `read` the skills of extensions that
    name no roles. What is not listed is done by Core's own text. Not recorded: it is looked up again when the work goes on."""
    out, procedures = dict(following), [following["procedure"]] + list(following.get("then", []))
    asking = following.get("extensions")
    paired = {}
    for procedure in procedures:
        rows = [item for item in methods(registry, procedure) if procedure != "extension-review" or item["stack"] in (asking or [])]
        if rows:
            paired[procedure] = [{key: item[key] for key in ("stack", "role", "path")} for item in rows]
    if paired:
        out["skills"] = paired
    if set(procedures) & {"improve-result", "solve-problem", "diagnose-work", "extension-review"}:
        plain = {item["name"] for item in registry.stacks if not item.get("roles")}
        paths = [item["path"] for item in required_skills(registry) if item["stack"] in plain]
        if paths:
            out["read"] = paths
    return out


def check_methods(registry):
    """Raise ValueError when a skill named for a role cannot be used. Asked before a work starts or a round is counted."""
    for procedure in PROCEDURES:
        methods(registry, procedure)

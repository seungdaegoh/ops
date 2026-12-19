"""Roles: the Core procedures whose method an extension may bring.

Core keeps the frame of a procedure (its input, records, limits, questions to the user); the SKILL an extension names for the
role says how it is done in that field. The program pairs the two, the agent does not choose. `stack.json`:

    "roles": {"diagnose": "skills/diagnose-report", "solve": "skills/solve-report", "improve": "skills/improve-report"}
"""
import hashlib
from pathlib import Path

PROCEDURES = {     # procedure -> role
    "request-intake": "plan", "plan": "plan", "review-plan": "plan",
    "retry-workflow": "retry",
    "improve-extension-skill": "prepare",
    "diagnose-work": "diagnose",
    "solve-problem": "solve",
    "improve-result": "improve",
    "finalize-work": "report",
    "extension-review": "verify",      # what a check asks for with need_agent; Core has no procedure of its own for it
}
ROLES = tuple(sorted(set(PROCEDURES.values())))
SHARED = ("improve", "verify")         # several extensions may bring these; of the others only one can be followed


def conflict(stacks):
    """Why these stacks cannot be on together, or None: two methods for one procedure, and no rule to choose."""
    taken = {}
    for stack in stacks:
        for role in stack.get("roles") or {}:
            if role in SHARED:
                continue
            if role in taken:
                return "%s and %s both bring the role %r; turn one of them off" % (taken[role], stack["name"], role)
            taken[role] = stack["name"]
    return None


def _usable(stack, role):
    """The skill of this role, unchanged since the stack was attached or synced. Never replaced silently by another method."""
    path = stack["roles"][role]
    skill = next((item for item in stack.get("skills", []) if item["path"] == path), None)
    file = Path(path)
    reason = ("is missing" if skill is None or not file.is_file() or file.is_symlink() else
              "changed since it was attached" if hashlib.sha256(file.read_bytes()).hexdigest() != skill.get("sha256") else None)
    if reason:
        raise ValueError("the %s skill of extension %s %s: %s. Show the user the change, then `stack sync`"
                         % (role, stack["name"], reason, path))
    return {"stack": stack["name"], "role": role, "name": skill["name"], "path": path}


def methods(registry, procedure):
    """The extension skills that say how this procedure is done; empty: Core's own text. A problem to solve has already shown the
    failure, so without a `solve` skill the `improve` skill is used at once."""
    role = PROCEDURES.get(procedure)
    stacks = sorted((item for item in registry.stacks if item.get("roles")), key=lambda item: item["name"])
    if role not in SHARED and role is not None:
        clash = conflict([dict(item, roles={role: 1}) for item in stacks if role in item["roles"]])
        if clash:
            raise ValueError(clash)
    for wanted in (role, "improve") if role == "solve" else (role,):
        found = [_usable(item, wanted) for item in stacks if wanted in item["roles"]]
        if found:
            return found
    return []

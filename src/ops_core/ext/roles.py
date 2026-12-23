"""Roles: the Core procedures whose method a plugin may bring.

Core keeps the frame of a procedure (its input, records, limits, questions to the user); the SKILL a plugin names for the role
says how it is done in that field. The program pairs the two, the agent does not choose. `plugin.json`:

    "skills": {"diagnose": "skills/diagnose-report", "solve": "skills/solve-report", "improve": "skills/improve-report"}
"""

PROCEDURES = {     # procedure -> role
    "request-intake": "plan", "plan": "plan", "review-plan": "plan",
    "retry-workflow": "retry",
    "improve-extension-skill": "prepare",  # existing work records
    "manage-extension": "prepare",
    "diagnose-work": "diagnose",
    "solve-problem": "solve",
    "improve-result": "improve",
    "finalize-work": "report",
    "extension-review": "verify",      # what a check asks for with need_agent; Core has no procedure of its own for it
}
ROLES = tuple(sorted(set(PROCEDURES.values())))
SHARED = ("improve", "verify")         # several plugins may bring these; of the others only one can be followed in a step


def applies(steps, step):
    return "*" in steps or step in steps


def overlap(first, second):
    return "*" in first or "*" in second or bool(set(first) & set(second))


def conflict(plugins):
    """Why these plugins ({name, steps, roles}) cannot be installed together, or None: two methods for one procedure in the same
    step, and no rule to choose."""
    taken = []
    for plugin in plugins:
        for role in plugin.get("roles") or ():
            if role in SHARED:
                continue
            for other, steps in [(name, steps) for wanted, name, steps in taken if wanted == role]:
                if overlap(steps, plugin["steps"]):
                    return "%s and %s both bring the role %r for the same step; only one can be installed" % (other, plugin["name"], role)
            taken.append((role, plugin["name"], plugin["steps"]))
    return None

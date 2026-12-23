"""Select internal procedures without exposing them as user-facing skills.

The agent-facing `talk` skill interprets natural-language requests and asks
this module for the matching procedure sequence. This module does not infer an
attended/autonomous step; a cycle or the `user_time` settings must declare it.
"""
from ops_core.ledger import user_time


_RUN = ("orchestrate", "execute-task", "verify-result", "finalize-work")

_SOLVE = ("orchestrate", "diagnose-work", "solve-problem", "execute-task", "verify-result", "finalize-work")

_ROUTES = {
    "plan": ("request-intake", "plan"),
    "run": _RUN,
    "status": ("status",),
    "diagnose": ("diagnose-work",),
    "solve": _SOLVE,
    "review-plan": ("review-plan",),
    "improve-extension": ("manage-extension",) + _RUN,
    "attach": ("manage-stack",),
    "create-extension": ("manage-extension",),
    "manage-extension": ("manage-extension",),
    "list-stacks": ("manage-stack",),
    "sync": ("manage-stack",),
    "detach": ("manage-stack",),
}

_RETRY_TARGETS = {
    "run": _RUN,
    "execution": _RUN,
    "plan": ("review-plan",),
    "problem": _SOLVE,
}


def route_request(intent, retry_target=None):
    """Return internal skill names for a normalized request intent.

    `intent` is supplied by the `talk` agent procedure, not guessed from
    runtime state. Retrying requires an explicit target so a whole cycle is
    never replayed by default.
    """
    if intent == "retry":
        if retry_target not in _RETRY_TARGETS:
            raise ValueError("retry requires target run, execution, plan, or problem")
        return _RETRY_TARGETS[retry_target]
    try:
        return _ROUTES[intent]
    except KeyError:
        raise ValueError("unknown talk intent: %s" % intent)


def step_kind(registry, step_name, settings=None):
    """The declared kind of a step, or None. With `settings` (the `user_time` block) declarations made there count too."""
    return user_time.declared_kind(settings or {"attended": [], "autonomous": []}, registry, step_name)


def present_completed_run(result, status_renderer, report_renderer):
    """Render final state before the report, after the run has already completed."""
    status_renderer(result)
    report_renderer(result)

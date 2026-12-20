"""Internal Core lifecycle calls used by the agent-facing talk procedure."""
from ops_core.ledger import gate, usage, user_time
from ops_core.plan import PlanStore, sync_view
from ops_core.plan.owner import PlanConflict, plan_owner
from ops_core.supervisor import role_gate, completion
from ops_core.supervisor.workflow import step_kind
from ops_core.work import record


def _kind(ctx, registry, name, strict=True):
    settings = user_time.deep_settings(ctx)
    kind = step_kind(registry, name, settings) if strict else user_time.declared_kind(settings, registry, name, strict=False)
    if kind is None:
        raise ValueError("step %r is not declared by a cycle or by the user_time settings" % name)
    return kind


def begin_step(ctx, registry, name):
    """Apply the declared time rule; fail closed when a requested step is undeclared."""
    command = "start" if _kind(ctx, registry, name) == "attended" else "call"
    return user_time.run(ctx, registry, command, name)    # user_time.run emits step.counted, once


def finish_step(ctx, registry, name):
    """Stop an attended time session or seal an autonomous step after its work ends."""
    command = "stop" if _kind(ctx, registry, name, strict=False) == "attended" else "seal"
    return user_time.run(ctx, registry, command, name)


def prepare_gate(ctx, registry, module, calls=1, samples=None):
    """The one budget-gate evaluation, shared by `ledger gate` and `gate_ai_call`: collect product usage, take the samples
    (given, or the recent calls of `module`), and evaluate. Returns (result, ledger, values)."""
    ledger, collection = usage.sync(ctx, registry)
    basis, found = None, []
    if samples:
        values = list(samples)
    else:
        values, basis, found = gate.collect_samples(ctx, registry, module, ledger)
    result = gate.evaluate(ctx, values, calls=calls, collection=collection, ledger=ledger, registry=registry, basis=basis, warnings=found)
    return result, ledger, values


def gate_ai_call(ctx, registry, module, calls=1):
    """Collect product usage, evaluate the Core budget gate, and return its evidence.

    The agent must not make the model call when `result['allowed']` is false.
    UsageSource collection is automatic and no manual token entry is involved. `ops ledger gate` runs the same code.
    """
    return prepare_gate(ctx, registry, module, calls)[0]


def save_plan_item(ctx, item, registry=None):
    """Persist a plan revision and refresh its generated read-only view. Plan checks of attached extensions run first and may
    refuse the save. An item becomes completed only when its newest result-making work passed `step verify`."""
    owner = plan_owner(ctx.config)
    if owner:
        raise PlanConflict("the plan file belongs to %r; update it by that stack's rules" % owner)
    store = PlanStore(ctx)
    if registry is not None:
        prior = next((row for row in store.list() if row["id"] == item.get("id")), None)
        if registry.plan_checks:
            registry.check_plan_item(ctx, item, prior)
        refused = role_gate.plan_refusal(registry, record.Store(ctx, registry), item, prior)
        if refused:
            raise PlanConflict("the item is not saved: %s" % refused)
        if item.get("status") == "completed" and not (prior and prior["status"] == "completed"):
            work_ids = list(dict.fromkeys(list(item.get("work_ids") or []) + list((prior or {}).get("work_ids") or [])))
            refused = completion.item_refusal(ctx, registry, record.Store(ctx, registry), work_ids)
            if refused:
                raise PlanConflict("the item is not completed: %s" % refused)
    saved = store.upsert(item, ctx.now)
    view = sync_view(ctx, store.list())
    return saved, view

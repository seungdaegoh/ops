"""Which role methods a work must have collected before it goes on.

A method is required only where the program knows its procedure happens: what `next` names before the next check, the report
before a completion, the plan when a plan item is made or changed. A method that is merely installed requires nothing. A
result counts only for the procedure and the round it was dispatched in.
"""
from ops_core.supervisor import rounds, skills

BEFORE_CHECK = ("diagnose-work", "solve-problem", "improve-result")


def since_last_check(events):
    """The events of the current round: those after the last `step verify`."""
    for index in range(len(events) - 1, -1, -1):
        if events[index]["event_type"] == "verify":
            return events[index + 1:]
    return events


def collected(events):
    """{(procedure, plugin)} of the role results that were collected. A failed or cancelled dispatch is not one."""
    return {(e["role_result"].get("procedure"), e["role_result"].get("plugin")) for e in events
            if e.get("role_result") and not e["role_result"].get("error") and not e["role_result"].get("cancelled")}


def missing(registry, step, events, procedures):
    """["procedure (plugin name)"] of the required methods that have no result in `events`."""
    have = collected(events)
    return ["%s (plugin %s)" % (procedure, row["plugin"]) for procedure in procedures
            for row in skills.methods(registry, step, procedure) if (procedure, row["plugin"]) not in have]


def before_check(registry, state, events):
    """The role procedures of this round that the next `step verify` needs."""
    following = rounds.next_step(events, registry, state["entrypoint"])
    named = [following["procedure"]] + list(following.get("then", []))
    needed = [p for p in BEFORE_CHECK if p in named]
    if not rounds.verdicts(events):
        if state.get("retry_of"):
            needed.insert(0, "retry-workflow")
        if rounds.declared_means(events):
            needed.insert(0, "improve-extension-skill")
    return missing(registry, state["entrypoint"], since_last_check(events), needed)


def ask(rows):
    return ("dispatch and collect the role of %s first (`step role <work_id> <procedure> --input ...`, then `step collect`)"
            % ", ".join(rows))


def plan_refusal(registry, store, item, prior):
    """Why this plan item must not be saved yet: a plugin brings the planning method and it was not followed.

    Only making an item or changing what it asks for is planning; a status change is not."""
    if prior and all(item.get(key, prior.get(key)) == prior.get(key) for key in ("title", "acceptance", "depends_on")):
        return None
    wanted = {plugin["name"] for plugin in registry.plugins if "plan" in plugin["skills"]}
    if not wanted:
        return None
    for state in store.all_states():
        if state["status"] != "running" or state.get("pending_role"):
            continue
        done = {plugin for procedure, plugin in collected(store.read_events(state["work_id"]))
                if procedure in ("request-intake", "plan", "review-plan")}
        applying = {row["plugin"] for row in skills.methods(registry, state["entrypoint"], "plan")}
        if applying and applying <= done:
            return None
    return ("plugin %s brings the planning method: begin the step, then `step role <work_id> plan --input ...` and "
            "`step collect` before the item is saved" % ", ".join(sorted(wanted)))

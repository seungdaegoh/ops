"""A work that makes a result is completed only with a pass record of `step verify` whose files are still the same.

Nothing is checked again here; the record is read. It guards every way to a completion: `step end`, `work finish` and a plan
item saved as completed. Closing a work as failed or abandoned never needs a pass.
"""
from ops_core.ledger import user_time
from ops_core.supervisor import rounds
from ops_core.work.record import RecordError


def needs_pass(ctx, registry, state):
    """Autonomous steps make a result; a conversation does not. A nested work is judged with its parent."""
    return not state["parent_work_id"] and user_time.declared_kind(
        user_time.deep_settings(ctx), registry, state["entrypoint"], strict=False) == "autonomous"


def refusal(ctx, registry, store, work_id):
    """Why this work must not be completed now, or None."""
    state = store.load(work_id)
    if not needs_pass(ctx, registry, state):
        return None
    how = "check the result against its criteria and run `step verify %s --criteria met|unmet`" % state["entrypoint"]
    done = rounds.verdicts(store.read_events(work_id))
    if not done:
        return "%s has no check of its result: %s" % (work_id, how)
    last = done[-1]
    if last["verdict"] != "pass":
        if last["next"].get("outcome") == "failed":
            return "%s used all %d rounds without a pass: close it as failed" % (work_id, rounds.MAX_FAILS)
        return "the last check of %s did not pass: do what its `next` says (%s), then %s" % (work_id, last["next"]["procedure"], how)
    if [{key: row.get(key) for key in ("name", "sha256")} for row in last["extensions"]] != rounds.extension_versions(registry):
        return "the extensions changed since %s passed: %s" % (work_id, how)
    for row in last["artifacts"]:
        path = rounds.locate(ctx, row["path"])
        if not path.is_file() or rounds.sha256_of(path) != row["sha256"]:
            return "%s changed since %s passed: %s" % (row["path"], work_id, how)
    return None


def item_refusal(ctx, registry, store, work_ids):
    """Why a plan item with these works must not become completed, or None. Its newest result-making work decides; one that was
    already completed went through `refusal` when it was closed."""
    states = []
    for work_id in work_ids:
        try:
            states.append(store.load(work_id))
        except RecordError:       # a work of another device: its record is not here, so it says nothing
            continue
    states = sorted((s for s in states if needs_pass(ctx, registry, s)), key=lambda s: (s["started_at"], s["work_id"]))
    if not states or states[-1]["status"] == "completed":
        return None
    if states[-1]["status"] in ("running", "paused"):
        return refusal(ctx, registry, store, states[-1]["work_id"])
    return "its last work %s ended as %s: run the item again and let the result pass first" % (states[-1]["work_id"], states[-1]["status"])

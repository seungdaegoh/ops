"""Which plan items can run now, and why the others are held. Read-only; decides nothing about the content of the work.

An item is runnable when it is `ready` or `in_progress` and every item it `depends_on` is `completed`. A held item carries its
reasons, so a blocked or broken part of the plan holds only what depends on it and the independent items go on.
"""


def waiting_reasons(item, by_id, together=()):
    """Why the dependencies of `item` do not let it run: a missing id, a cycle, or an item not completed yet.

    A dependency named in `together` (started in the same step) is not waited for; a missing one or a cycle still holds."""
    reasons = []
    cycle = _cycle(item["id"], by_id)
    if cycle:
        reasons.append("dependency cycle %s" % " -> ".join(cycle))
    for name in item.get("depends_on") or []:
        other = by_id.get(name)
        if other is None:
            reasons.append("missing dependency %s" % name)
        elif other["status"] != "completed" and name not in together and not cycle:
            reasons.append("waiting for %s (%s)" % (name, other["status"]))
    return reasons


def _cycle(start, by_id):
    """A dependency path from `start` back to itself through items that are not completed, or None."""
    queue, seen = [[start]], set()
    while queue:
        path = queue.pop(0)
        for name in by_id[path[-1]].get("depends_on") or []:
            if name == start:
                return path + [name]
            if name in by_id and name not in seen and by_id[name]["status"] != "completed":
                seen.add(name)
                queue.append(path + [name])
    return None


def readiness(items):
    """{"runnable": [...], "held": [...], "done": [ids]} in the order of the plan. Cancelled items are left out."""
    by_id = {item["id"]: item for item in items}
    runnable, held, done = [], [], []
    for item in items:
        status = item["status"]
        if status == "cancelled":
            continue
        if status == "completed":
            done.append(item["id"])
            continue
        reasons = waiting_reasons(item, by_id)
        if status == "planned":
            reasons.insert(0, "not cleared by the user")
        elif status == "blocked":
            reasons.insert(0, "blocked: %s" % ("; ".join(item.get("open_questions") or []) or "no reason saved"))
        if reasons:
            held.append({"id": item["id"], "title": item["title"], "status": status, "reasons": reasons})
        else:
            runnable.append({"id": item["id"], "title": item["title"], "status": status})
    return {"runnable": runnable, "held": held, "done": done}

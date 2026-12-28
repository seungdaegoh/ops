"""Which instruction text a work was given: the name, place and hash of each, recorded by the program in the work record.

This shows that a text was handed over, not that it was followed. The text itself is never stored.
"""
import hashlib
from pathlib import Path

from ops_core.work import record

NOTE = "instructions handed over"
CALL = "plugin code called"
REQUIRED = "a record of instructions is required"
DIRECT = "skill file read without ops"


def row(source, name, path, origin=None, round_no=None):
    return {"source": source, "from": origin or source, "name": name, "path": str(path),
            "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "round": round_no, "level": "program"}


def add(store, work_id, now, entry):
    """Record one row once. Raises when it cannot be written, so that nothing is handed over unrecorded."""
    if any(found == entry for found in rows(store, work_id)):
        return
    store.append(work_id, {"event_type": "checkpoint", "at": record.iso(now), "note": NOTE, "refs": [entry["path"]], "trace": entry})


def caller(store, work_id, now):
    """For rounds: record "started" before plugin code runs and its outcome after. Raises when it cannot be written, so that
    code is not run unrecorded. `.written` counts the events added."""
    def note(plugin, point, state):
        store.append(work_id, {"event_type": "checkpoint", "at": record.iso(now), "note": CALL,
                               "call": {"plugin": plugin, "point": point, "state": state, "level": "program"}})
        note.written += 1
    note.written = 0
    return note


def calls(store, work_id):
    """One row for each call; a call whose outcome was never written stays "started"."""
    found = []
    for event in store.read_events(work_id):
        if event.get("note") != CALL or not event.get("call"):
            continue
        row = event["call"]
        open_row = next((r for r in found if r["state"] == "started" and (r["plugin"], r["point"]) == (row["plugin"], row["point"])), None)
        if row["state"] != "started" and open_row:
            open_row["state"] = row["state"]
        else:
            found.append(dict(row))
    return found


def add_direct(store, work_id, now, start, end):
    """Record the skill files of the workspace that a conversation read by itself: no program handed them over. A log that
    cannot be read finds nothing; a tool that keeps no log cannot be checked at all."""
    root = Path(store.ctx.root).resolve()
    own = Path(__file__).resolve().parents[3] / "skills"      # Core's talk skill: the tool's pointer file asks to read it
    handed = {Path(row["path"]).resolve() for row in rows(store, work_id) + direct(store, work_id)}
    for source in store.registry.conversation_sources:
        reads = getattr(source, "reads", None)
        if not reads:
            continue
        for text in reads(store.ctx, work_id, start, end):
            path = (root / text).resolve()
            if path in handed or not path.is_file() or root not in path.parents or own in path.parents:
                continue
            if {".claude", ".agents"} & set(path.relative_to(root).parts):     # the pointer files of the agent tools
                continue
            handed.add(path)
            entry = {"name": path.parent.name, "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                     "level": "not through ops"}
            store.append(work_id, {"event_type": "checkpoint", "at": record.iso(now), "note": DIRECT, "direct": entry})


def direct(store, work_id):
    return [event["direct"] for event in store.read_events(work_id) if event.get("note") == DIRECT and event.get("direct")]


def rows(store, work_id):
    return [event["trace"] for event in store.read_events(work_id) if event.get("note") == NOTE and event.get("trace")]


def require(store, work_id, now):
    """Mark a work that may only be completed with a record of what it followed. Works begun before this carry no mark."""
    if not any(e.get("note") == REQUIRED for e in store.read_events(work_id)):
        store.append(work_id, {"event_type": "checkpoint", "at": record.iso(now), "note": REQUIRED})


def missing(store, work_id):
    """True when the work is marked and nothing it followed was recorded."""
    events = store.read_events(work_id)
    return (any(e.get("note") == REQUIRED for e in events)
            and not any(e.get("note") == NOTE or e.get("role_dispatch") for e in events))


def roles(store, work_id):
    """The role methods dispatched, from the record the roles keep themselves."""
    found = {}
    for event in store.read_events(work_id):
        ticket = event.get("role_dispatch")
        if ticket:
            method = ticket.get("method") or {}
            found[ticket["dispatch_id"]] = {"procedure": ticket.get("procedure"), "plugin": method.get("plugin"),
                                            "option": ticket.get("selected_option"), "reason": ticket.get("selection_reason"),
                                            "skills": ticket.get("skill_versions") or {}, "level": "program"}
    return list(found.values())


def show(store, work_id=None, task=None):
    """One entry for the work, or for every work of a plan item, oldest first."""
    if work_id:
        states = [store.load(work_id)]
    else:
        states = sorted((s for s in store.all_states() if task in s["task_ids"]), key=lambda s: (s["started_at"], s["work_id"]))
    return [{"work_id": s["work_id"], "step": s["entrypoint"], "title": s.get("title") or "", "status": s["status"],
             "instructions": rows(store, s["work_id"]), "calls": calls(store, s["work_id"]), "roles": roles(store, s["work_id"]),
             "not_through_ops": direct(store, s["work_id"]),
             "commands": [e["external"] for e in store.read_events(s["work_id"]) if e.get("external")]} for s in states]

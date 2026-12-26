"""Which instruction text a work was given: the name, place and hash of each, recorded by the program in the work record.

This shows that a text was handed over, not that it was followed. The text itself is never stored.
"""
import hashlib
from pathlib import Path

from ops_core.work import record

NOTE = "instructions handed over"
CALL = "plugin code called"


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


def rows(store, work_id):
    return [event["trace"] for event in store.read_events(work_id) if event.get("note") == NOTE and event.get("trace")]


def show(store, work_id=None, task=None):
    """One entry for the work, or for every work of a plan item, oldest first."""
    if work_id:
        states = [store.load(work_id)]
    else:
        states = sorted((s for s in store.all_states() if task in s["task_ids"]), key=lambda s: (s["started_at"], s["work_id"]))
    return [{"work_id": s["work_id"], "step": s["entrypoint"], "title": s.get("title") or "", "status": s["status"],
             "instructions": rows(store, s["work_id"]), "calls": calls(store, s["work_id"])} for s in states]

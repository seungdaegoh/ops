"""Append-history structured plan store with atomic updates."""
import json
import os
import re
import tempfile

from ops_core.core.lock import lock_exclusive, replace_atomic, unlock
from ops_core.plan import project

# a line of the source list: bullet, optional [boxes] and [tags], the first word, the rest
_LIST_LINE = re.compile(r"^\s*[-*]\s+(?:\[[^\]]*\]\s*)*(\S+)\s+(.*)$")
# a word that is an identifier: starts with a letter and holds a hyphen and a digit, e.g. A-12 or D-065~D-068
_WRITTEN_ID = re.compile(r"^(?=.*-)(?=.*\d)[A-Za-z][A-Za-z0-9]*(?:[-~_.]+[A-Za-z0-9]+)+$")


def written_id(source, title, given):
    """The id the source list writes for `title` when `given` is a changed copy of it, else None. A line counts when the
    title starts at its beginning (with or without the written id); a changed copy has no number or the same first one."""
    if len(title) < 4:
        return None
    first = lambda text: (re.findall(r"\d+", text) or [None])[0]
    for line in source.splitlines():
        found = _LIST_LINE.match(line)
        if not found or not _WRITTEN_ID.match(found.group(1)):
            continue
        word, rest = found.groups()
        if not (("%s %s" % (word, rest)).startswith(title) or rest.startswith(title)):
            continue
        if word != given and first(given) in (None, first(word)):
            return word
    return None


VERDICTS = ("met", "unmet", "unknown")


class PlanStore:
    SCHEMA_VERSION = 1

    def __init__(self, ctx):
        self.ctx = ctx
        self.root = ctx.root
        self.path = ctx.state_dir / "plan" / "items.json"
        self.lock_path = self.path.with_suffix(".lock")

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"schema_version": self.SCHEMA_VERSION, "items": []}
        if data.get("schema_version") != self.SCHEMA_VERSION:
            raise ValueError("unsupported plan schema_version: %r" % data.get("schema_version"))
        if not isinstance(data.get("items"), list):
            raise ValueError("plan items must be a list")
        return data

    def list(self):
        return list(self.read()["items"])

    def upsert(self, item, at):
        """Create or revise an item while preserving every prior revision. An item given without an `id` is a new item: Core
        gives it `<project code>-T-<number>` (`T-<number>` without a code), so ids made from a person's request look alike."""
        if any(not item.get(key) for key in ("title", "status")) or ("id" in item and not item["id"]):
            raise ValueError("plan item requires title and status (and an id, unless Core is to give a new item one)")
        if item["status"] not in ("planned", "ready", "in_progress", "blocked", "completed", "cancelled"):
            raise ValueError("unsupported plan status: %r" % item["status"])
        questions = item.get("open_questions")
        if questions is not None and not (isinstance(questions, list) and all(isinstance(q, str) and q for q in questions)):
            raise ValueError("open_questions must be a list of non-empty text")
        phase = item.get("phase")
        if phase is not None and (isinstance(phase, bool) or not isinstance(phase, int) or phase < 1):
            raise ValueError("phase is a whole number of 1 or more; got %r" % (phase,))
        depends = item.get("depends_on")
        if depends is not None and not (isinstance(depends, list) and all(isinstance(d, str) and d and d != item.get("id") for d in depends)):
            raise ValueError("depends_on must be a list of ids of other plan items; got %r" % (depends,))
        if item["status"] in ("ready", "in_progress", "completed") and not item.get("acceptance"):
            raise ValueError("a %s plan item requires acceptance criteria" % item["status"])
        if item["status"] in ("planned", "blocked") and not (item.get("acceptance") or questions):
            raise ValueError("a %s plan item requires acceptance or open_questions" % item["status"])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+") as lock:
            lock_exclusive(lock)
            try:
                data = self.read()
                items = data["items"]
                updated = dict(item)
                if "id" not in updated:                  # a new item without an id: Core numbers it
                    updated["project"] = project.item_code(self.ctx, updated) or updated.get("project")
                    if not updated["project"]:
                        del updated["project"]
                    updated["number"] = project.next_number(self.ctx, updated, items)
                    taken = {row["id"] for row in items}
                    while project.make_id(updated.get("project"), updated["number"]) in taken:
                        updated["number"] += 1
                    updated["id"] = project.make_id(updated.get("project"), updated["number"])
                    item = dict(updated)
                prior = next((row for row in items if row["id"] == item["id"]), None)
                if not prior:
                    self._check_written_id(item, items)
                if prior:
                    for key in ("number", "project"):      # given once, when the item is created; a revision keeps them
                        if key in prior and key not in updated:
                            updated[key] = prior[key]
                else:
                    code = project.item_code(self.ctx, updated)
                    if code and "project" not in updated:
                        updated["project"] = code
                    updated.setdefault("number", project.next_number(self.ctx, updated, items))
                updated.setdefault("depends_on", [])
                updated.setdefault("work_ids", list(prior.get("work_ids", [])) if prior else [])    # a link Core made survives a status change
                self._check_leftovers(updated, prior, items)
                self._check_verification(updated, prior)
                updated["updated_at"] = at.isoformat()
                if prior:
                    updated["revision"] = int(prior.get("revision", 1)) + 1
                    history = list(prior.get("history", []))
                    history.append({key: value for key, value in prior.items() if key != "history"})
                    updated["history"] = history
                    index = items.index(prior)
                    items[index] = updated
                else:
                    updated["revision"] = 1
                    updated["history"] = []
                    items.append(updated)
                self._write(data)
                return updated
            finally:
                unlock(lock)

    def _check_written_id(self, item, items):
        """A new item carries the id its source list writes: an id changed while copying would split one item in two."""
        from ops_core.plan.view import DEFAULT_VIEW
        try:
            source = (self.root / DEFAULT_VIEW).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return
        word = written_id(source, item["title"], item["id"])
        if word and word not in {row["id"] for row in items}:   # once the written id is saved, this is another item
            raise ValueError("the source list writes the id of this item as %r, not %r: copy it character for character"
                             % (word, item["id"]))

    @staticmethod
    def _check_leftovers(item, prior, items):
        """Completing an item says what is left: ids of other plan items, or an empty list for nothing. This holds for every
        completion, also for an item no work record is linked to: a plan item completed by hand must not skip the evidence."""
        if "leftovers" not in item and prior and prior.get("status") == item["status"] == "completed" and "leftovers" in prior:
            item["leftovers"] = prior["leftovers"]
        left = item.get("leftovers")
        if left is None:
            if item["status"] == "completed" and not (prior and prior.get("status") == "completed"):
                raise ValueError("completing a plan item requires leftovers: the ids of the plan items "
                                 "holding what was not done (save those first), or [] when nothing is left")
            return
        known = {row["id"] for row in items} - {item["id"]}
        if not (isinstance(left, list) and all(isinstance(i, str) and i in known for i in left)):
            raise ValueError("leftovers must be a list of ids of other plan items that exist; got %r" % (left,))

    @staticmethod
    def _check_verification(item, prior):
        """Completing an item shows how every acceptance line was checked: met, with evidence. A completion without a work record
        needs the same evidence; otherwise `plan upsert` with status completed would skip the whole gate."""
        again = bool(prior) and prior.get("status") == item["status"] == "completed" and prior.get("acceptance") == item.get("acceptance")
        if "verification" not in item and again and "verification" in prior:
            item["verification"] = prior["verification"]
        rows = item.get("verification")
        if rows is not None and not (isinstance(rows, list) and all(
                isinstance(r, dict) and isinstance(r.get("criterion"), str) and r["criterion"].strip()
                and r.get("verdict") in VERDICTS and isinstance(r.get("evidence", ""), str) for r in rows)):
            raise ValueError("verification must be a list of {criterion, verdict: met|unmet|unknown, evidence}")
        if item["status"] != "completed" or again:
            return
        rows = rows or []
        failed = ["%s (%s)" % (r["criterion"], r["verdict"]) for r in rows if r["verdict"] != "met"]
        if failed:
            raise ValueError("a plan item with a criterion that is not met is not completed: %s. Fix it and check it again, "
                             "or save the item as in_progress or blocked" % "; ".join(failed))
        acceptance = item["acceptance"]
        lines = [acceptance] if isinstance(acceptance, str) else list(acceptance)
        shown = {r["criterion"].strip() for r in rows if r.get("evidence", "").strip()}
        missing = [str(line) for line in lines if str(line).strip() not in shown]
        if missing:
            raise ValueError("completing a plan item requires verification: for every acceptance line, word for "
                             "word, {\"criterion\": line, \"verdict\": \"met\", \"evidence\": what you checked}. "
                             "Without evidence: %s" % "; ".join(missing))

    def link_work(self, item_id, work_id, at):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+") as lock:
            lock_exclusive(lock)
            try:
                data = self.read()
                item = next((row for row in data["items"] if row["id"] == item_id), None)
                if item is None:
                    raise KeyError("unknown plan item: %s" % item_id)
                if work_id not in item["work_ids"]:
                    previous = {key: value for key, value in item.items() if key != "history"}
                    item["work_ids"].append(work_id)
                    item["updated_at"] = at.isoformat()
                    item["revision"] = int(item.get("revision", 1)) + 1
                    history = list(item.get("history", []))
                    history.append(previous)
                    item["history"] = history
                    self._write(data)
                return item
            finally:
                unlock(lock)

    def _write(self, data):
        fd, temporary = tempfile.mkstemp(prefix=".items-", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            replace_atomic(temporary, str(self.path))
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

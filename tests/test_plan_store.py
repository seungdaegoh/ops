import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timezone


from ops_core.core.context import Context
from ops_core.plan.store import PlanStore


def make_store(tmp_path):
    ctx = Context.create(tmp_path, environ={"OPS_STATE_DIR": str(tmp_path / "state")})
    return PlanStore(ctx)


class PlanStoreTest(unittest.TestCase):
    def fresh(self):
        """A new temporary folder (and, for stack tests, a workspace that has run setup)."""
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        tmp_path = Path(holder.name)
        return tmp_path

    def test_plan_store_creates_and_preserves_revisions(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        original = {"id": "T-001", "title": "Parse input", "status": "planned", "acceptance": ["parser works"]}
        store.upsert(original, at)
        revised = dict(original, status="ready", acceptance=["parser handles empty input"])
        updated = store.upsert(revised, at)

        assert updated["revision"] == 2
        assert updated["status"] == "ready"
        assert len(updated["history"]) == 1
        assert updated["history"][0]["status"] == "planned"
        assert store.list() == [updated]

    def test_plan_store_validates_required_fields_and_status(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "requires title and status"):
            store.upsert({"id": "T-1", "title": "missing status"}, at)
        with self.assertRaisesRegex(ValueError, "requires title and status"):
            store.upsert({"id": "", "title": "empty id", "status": "planned", "open_questions": ["?"]}, at)
        made = store.upsert({"title": "no id: Core numbers it", "status": "planned", "open_questions": ["?"]}, at)
        assert made["id"] == "T-01" and made["number"] == 1
        with self.assertRaisesRegex(ValueError, "unsupported plan status"):
            store.upsert({"id": "T-2", "title": "bad", "status": "unknown", "acceptance": ["ok"]}, at)

    def test_plan_store_links_work_once(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        store.upsert({"id": "T-003", "title": "Test", "status": "ready", "acceptance": ["passes"]}, at)
        store.link_work("T-003", "W-1", at)
        item = store.link_work("T-003", "W-1", at)
        assert item["work_ids"] == ["W-1"]
        with self.assertRaisesRegex(KeyError, "unknown plan item"):
            store.link_work("missing", "W-2", at)

    def test_a_planned_item_may_have_open_questions_instead_of_acceptance(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        saved = store.upsert({"id": "T-9", "title": "Not yet clear", "status": "planned", "open_questions": ["Which report format?"]}, at)
        assert saved["open_questions"] == ["Which report format?"]
        blocked = store.upsert({"id": "T-10", "title": "Waiting", "status": "blocked", "open_questions": ["Who approves?"]}, at)
        assert blocked["status"] == "blocked"

    def test_a_started_or_finished_item_needs_acceptance(self):
        for status in ["ready", "in_progress", "completed"]:
            with self.subTest(status=status):
                tmp_path = self.fresh()
                store = make_store(tmp_path)
                at = datetime(2026, 12, 8, tzinfo=timezone.utc)
                with self.assertRaisesRegex(ValueError, "acceptance"):
                    store.upsert({"id": "T-11", "title": "No criteria", "status": status, "open_questions": ["still unknown"]}, at)

    def test_a_planned_item_with_neither_acceptance_nor_questions_is_refused(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "acceptance or open_questions"):
            store.upsert({"id": "T-12", "title": "Empty", "status": "planned"}, at)

    def test_open_questions_must_be_a_list_of_text(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "open_questions"):
            store.upsert({"id": "T-13", "title": "Bad", "status": "planned", "open_questions": "one string"}, at)
        with self.assertRaisesRegex(ValueError, "open_questions"):
            store.upsert({"id": "T-13", "title": "Bad", "status": "planned", "open_questions": [1]}, at)

    def test_a_cancelled_item_needs_neither(self):
        tmp_path = self.fresh()
        store = make_store(tmp_path)
        at = datetime(2026, 12, 8, tzinfo=timezone.utc)
        assert store.upsert({"id": "T-14", "title": "Dropped", "status": "cancelled"}, at)["status"] == "cancelled"

    def test_upsert_keeps_the_work_links_when_the_caller_does_not_pass_them(self):
        tmp_path = self.fresh()
        """Found by core_checks (plan_and_run_one): saving a status change dropped work_ids, so the item lost its link to the work."""
        store = make_store(tmp_path)
        at = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
        store.upsert({"id": "T-5", "title": "t", "status": "ready", "acceptance": ["a"]}, at)
        store.link_work("T-5", "W-1", at)
        checked = [{"criterion": "a", "verdict": "met", "evidence": "seen"}]
        item = store.upsert({"id": "T-5", "title": "t", "status": "completed", "acceptance": ["a"], "leftovers": [], "verification": checked}, at)
        assert item["work_ids"] == ["W-1"]
        explicit = store.upsert({"id": "T-5", "title": "t", "status": "completed", "acceptance": ["a"], "work_ids": ["W-1", "W-2"]}, at)
        assert explicit["work_ids"] == ["W-1", "W-2"]      # what the caller passes is kept as given


SOURCE = """## Done
- [x] [Done] D-065~D-068 runner and scoring decisions - changed: 2026-12-08
- [ ] RU-7 harden the record (reject a repeated number, read-only snapshots) - changed: 2026-12-09
- [ ] write the release notes
"""


class WrittenIdTest(unittest.TestCase):
    """A new item must carry the id the source list writes for that title."""

    def store(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        (root / "todo.md").write_text(SOURCE, encoding="utf-8")
        return make_store(root)

    def save(self, store, ident, title):
        return store.upsert({"id": ident, "title": title, "status": "planned", "acceptance": ["done"]},
                            datetime(2026, 12, 8, tzinfo=timezone.utc))

    def test_a_changed_id_is_refused_with_the_written_one(self):
        store = self.store()
        for title in ("D-065~D-068 runner and scoring decisions", "runner and scoring decisions"):
            with self.assertRaises(ValueError) as caught:
                self.save(store, "D-065-068", title)
            self.assertIn("D-065~D-068", str(caught.exception))
        self.assertEqual(store.list(), [])

    def test_the_written_id_is_saved(self):
        store = self.store()
        self.assertEqual(self.save(store, "D-065~D-068", "D-065~D-068 runner and scoring decisions")["id"], "D-065~D-068")

    def test_a_part_left_over_gets_its_own_id(self):
        store = self.store()
        self.save(store, "RU-7", "harden the record (reject a repeated number, read-only snapshots)")
        self.save(store, "RU-7-F1", "read-only snapshots")
        self.save(store, "RU-7-F2", "harden the record")          # the written id is already in the plan
        self.assertEqual([i["id"] for i in store.list()], ["RU-7", "RU-7-F1", "RU-7-F2"])

    def test_a_line_without_an_id_does_not_bind_one(self):
        store = self.store()
        self.assertEqual(self.save(store, "T-1", "write the release notes")["id"], "T-1")


if __name__ == "__main__":
    unittest.main()

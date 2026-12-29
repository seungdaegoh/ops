"""The hash-chained audit ledger that plugins use (ledger/audit_ledger.py)."""
import json
import tempfile
import unittest
from pathlib import Path

from ops_core.ledger.audit_ledger import AuditLedger, LedgerError, file_sha256


class Schema:
    stream_key = "case_id"
    stream_prefix = "C"
    types = ("open", "note", "close", "reopen")
    roles = ("author", "reviewer")
    open_stream_type = "open"
    closing_type = "close"
    after_close_types = ("reopen",)

    def check(self, event, prior, ledger):
        return ["a note needs text"] if event["type"] == "note" and not event["body"].get("text") else []


class AuditLedgerTest(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.times = ["2026-12-29T10:%02d:00+09:00" % n for n in range(60)]
        self.ledger = AuditLedger(self.root / "audit", self.root, Schema(), clock=lambda: self.times.pop(0))

    def open(self):
        return self.ledger.append("open", "author", "a")["case_id"]

    def note(self, case, **extra):
        extra.setdefault("body", {"text": "x"})
        return self.ledger.append("note", "author", "a", stream_id=case, **extra)

    def test_streams_are_numbered_and_the_chain_verifies(self):
        first, second = self.open(), self.open()
        self.assertEqual((first, second), ("C-001", "C-002"))
        self.note(first)
        self.assertEqual(self.ledger.verify(), ([], []))

    def test_a_changed_line_is_found(self):
        self.note(self.open())
        rows = [json.loads(line) for line in self.ledger.path.read_text().splitlines()]
        rows[0]["actor"] = "someone else"
        self.ledger.path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        errors, _ = self.ledger.verify()
        self.assertTrue(any("hash does not match" in e for e in errors), errors)

    def test_a_removed_line_is_found(self):
        case = self.open()
        self.note(case)
        self.note(case)
        lines = self.ledger.path.read_text().splitlines(keepends=True)
        self.ledger.path.write_text(lines[0] + lines[2])
        errors, _ = self.ledger.verify()
        self.assertTrue(any("prev_hash" in e for e in errors), errors)

    def test_a_refused_event_is_not_written(self):
        case = self.open()
        before = self.ledger.path.read_bytes()
        for kwargs in ({"body": {}}, {"body": {"text": "x"}, "at": "2026-12-29T09:00:00+09:00"},
                       {"body": {"text": "x"}, "at": "2026-12-29 09:00"}, {"body": {"text": "x"}, "basis": "guessed"}):
            with self.assertRaises(LedgerError):
                self.note(case, **kwargs)
        with self.assertRaises(LedgerError):
            self.ledger.append("note", "stranger", "a", stream_id=case, body={"text": "x"})
        with self.assertRaises(LedgerError):
            self.note("C-009")                       # never opened
        self.assertEqual(self.ledger.path.read_bytes(), before)

    def test_a_closed_stream_takes_only_what_may_follow(self):
        case = self.open()
        self.ledger.append("close", "author", "a", stream_id=case)
        with self.assertRaisesRegex(LedgerError, "closed"):
            self.note(case)
        self.ledger.append("reopen", "author", "a", stream_id=case)

    def test_reserved_data_is_never_a_basis(self):
        (self.ledger.dir).mkdir(parents=True)
        (self.ledger.dir / "policy.json").write_text(json.dumps({"reserved_globs": ["heldout/*"]}))
        (self.root / "heldout").mkdir()
        (self.root / "heldout/a.txt").write_text("secret")
        case = self.open()
        with self.assertRaisesRegex(LedgerError, "reserved"):
            self.note(case, refs=[{"path": "heldout/a.txt", "use": "basis"}])
        with self.assertRaisesRegex(LedgerError, "does not exist"):
            self.note(case, refs=[{"path": "none.txt", "use": "basis"}])

    def test_a_ref_that_changed_is_a_warning_and_an_error_when_strict(self):
        data = self.root / "data.txt"
        data.write_text("one")
        event = self.note(self.open(), refs=["data.txt"])
        self.assertEqual(event["refs"][0]["sha256"], file_sha256(data))
        data.write_text("two")
        errors, warnings = self.ledger.verify()
        self.assertEqual((errors, len(warnings)), ([], 1))
        self.assertEqual(len(self.ledger.verify(strict=True)[0]), 1)
        data.unlink()
        self.assertTrue(any("does not resolve" in e for e in self.ledger.verify()[0]))


if __name__ == "__main__":
    unittest.main()

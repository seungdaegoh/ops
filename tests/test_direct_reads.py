"""A skill file a conversation read by itself is listed as not handed over by Ops."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ops_core.ext.registry import Registry
from ops_core.extensions.conversation_logs import ConversationLogs
from ops_core.work import trace


class Store:
    def __init__(self, ctx, registry):
        self.ctx, self.registry, self.events = ctx, registry, []

    def read_events(self, work_id):
        return list(self.events)

    def append(self, work_id, event):
        self.events.append(event)


class DirectReadTest(unittest.TestCase):
    def test_read_skill_files_of_the_workspace_are_listed_once(self):
        import os
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "ws"
            for folder in ("lib/a", "lib/b", "lib/c", "lib/handed", ".claude/skills/talk"):
                (root / folder).mkdir(parents=True)
                (root / folder / "SKILL.md").write_text(folder, encoding="utf-8")
            logs = Path(tmp) / "logs"
            logs.mkdir()
            now = datetime.now(timezone.utc)

            def call(name, **given):
                return {"type": "assistant", "timestamp": now.isoformat(),
                        "message": {"content": [{"type": "tool_use", "name": name, "input": given}]}}

            records = [{"type": "user", "timestamp": now.isoformat(), "message": {"content": "work W-1"}},
                       call("Read", file_path=str(root / "lib/a/SKILL.md")),
                       call("Bash", command="cat lib/b/SKILL.md"),
                       call("Bash", command="ls lib/c/SKILL.md"),                      # named, not read
                       call("Read", file_path=str(root / "lib/handed/SKILL.md")),
                       call("Read", file_path=str(root / ".claude/skills/talk/SKILL.md")),
                       call("Read", file_path=str(root / "lib/a/SKILL.md"))]
            (logs / "s.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
            old = os.environ.get("OPS_TRANSCRIPT_DIR"), os.environ.get("OPS_EVENT_LOG_DIR")
            os.environ["OPS_TRANSCRIPT_DIR"], os.environ["OPS_EVENT_LOG_DIR"] = str(logs), str(Path(tmp) / "none")
            try:
                registry = Registry()
                registry.add_conversation_source(ConversationLogs())
                store = Store(SimpleNamespace(root=root), registry)
                store.events.append({"note": trace.NOTE, "trace": {"path": str(root / "lib/handed/SKILL.md")}})
                start, end = now - timedelta(minutes=1), now + timedelta(minutes=1)
                trace.add_direct(store, "W-1", now, start, end)
                trace.add_direct(store, "W-1", now, start, end)
                self.assertEqual([r["name"] for r in trace.direct(store, "W-1")], ["a", "b"])
                trace.add_direct(store, "W-2", now, start, end)                        # a log that does not name the work
                self.assertEqual(len(trace.direct(store, "W-1")), 2)
            finally:
                for key, value in zip(("OPS_TRANSCRIPT_DIR", "OPS_EVENT_LOG_DIR"), old):
                    os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)


if __name__ == "__main__":
    unittest.main()

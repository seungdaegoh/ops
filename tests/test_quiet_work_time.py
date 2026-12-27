import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path
from unittest import mock

from ops_core.extensions import conversation_logs
from ops_core.work import record as wr
from tests.helpers import TZ, TempRoot, at

WID = "W-20261130-090000-0001"


class QuietWorkTimeTest(TempRoot):
    def setUp(self):
        super().setUp()
        self.logs = self.root / "logs"
        self.logs.mkdir()
        patch = mock.patch.dict(os.environ, {"OPS_TRANSCRIPT_DIR": str(self.logs),
                                             "OPS_EVENT_LOG_DIR": str(self.root / "none")})
        patch.start()
        self.addCleanup(patch.stop)
        self.reg = self.registry()
        conversation_logs.register(self.reg)

    def log(self, name, *records):
        lines = [json.dumps({"timestamp": "2026-11-30T%s:00%s" % (clock, TZ), "type": "user", "content": text})
                 for clock, text in records]
        (self.logs / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def state(self, end="14:00"):
        return {"work_id": WID, "status": "completed", "parent_work_id": None, "entrypoint": "x",
                "started_at": "2026-11-30T09:00:00" + TZ, "finished_at": "2026-11-30T%s:00%s" % (end, TZ),
                "segments": [{"start": "2026-11-30T09:00:00" + TZ, "end": "2026-11-30T%s:00%s" % (end, TZ)}]}

    def hours(self, state):
        ctx = self.ctx("2026-11-30T14:00:00" + TZ)
        return wr.elapsed_seconds(wr.without_quiet(ctx, self.reg, state, at("2026-11-30T14:00:00" + TZ))) / 3600

    def test_time_the_app_was_closed_is_not_ai_time(self):
        self.log("a.jsonl", ("09:00", WID), ("09:20", "x"), ("13:40", "back"), ("14:00", "done"))
        self.assertAlmostEqual(self.hours(self.state()), 40 / 60)
        store = wr.Store(self.ctx("2026-11-30T14:00:00" + TZ), self.reg)
        done = wr.account(store, self.state(), at("2026-11-30T14:00:00" + TZ))
        self.assertAlmostEqual(done[0], 40 / 60, places=4)

    def test_another_conversation_does_not_keep_the_work_running(self):
        self.log("a.jsonl", ("09:00", WID), ("09:20", "x"), ("13:40", "back"), ("14:00", "done"))
        self.log("b.jsonl", *[("%02d:%02d" % (h, m), "y") for h in range(9, 14) for m in (0, 20, 40)])
        self.assertAlmostEqual(self.hours(self.state()), 40 / 60)

    def test_waiting_for_a_background_task_is_kept(self):
        self.log("a.jsonl", ("09:00", WID), ("09:10", "x"),
                 ("10:50", "<task-notification> <status>completed</status>"), ("11:00", "done"))
        self.assertAlmostEqual(self.hours(self.state("11:00")), 2.0)

    def test_without_a_log_the_wall_clock_stays(self):
        self.assertAlmostEqual(self.hours(self.state()), 5.0)


class NoHomeTest(unittest.TestCase):
    def test_an_environment_without_a_home_folder_has_no_log_and_does_not_fail(self):
        from ops_core.extensions.conversation_logs import ConversationLogs
        with mock.patch.object(Path, "home", side_effect=RuntimeError("no home")), mock.patch.dict("os.environ", {}, clear=True):
            folders = ConversationLogs._folders(SimpleNamespace(root=Path("nowhere")))
        self.assertFalse(any(folder.exists() for folder in folders))

if __name__ == "__main__":
    unittest.main()

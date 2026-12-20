import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_queue as queue
import workbench_watch as watch


class WatchTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home = root / "workspace"
        home.mkdir()
        data = home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=home, DATA=data, DB=data / "history.sqlite3"))
        path = root / "hammer/main"
        path.mkdir(parents=True)
        self.spec = dict(mod="hammer", checkout=str(path), revision="a"*40, targets=["26.3-fabric"],
                         kind="parity", resources=["checkout:hammer"], branch="main", dirty=None, scope="Full",
                         offline=False)
        self.build = self.enterContext(patch.object(queue, "build_spec", return_value=self.spec))
        self.diff = self.enterContext(patch.object(watch.analysis, "regress"))
        self.change("a", "src/Mining.java")
        self.execute = self.enterContext(patch.object(watch, "execute"))

    def change(self, revision, path):
        self.spec["revision"] = revision * 40
        self.diff.return_value = dict(base="0"*40, revision=self.spec["revision"], dirty=None,
                                      unmapped=[path], checks=[], gaps=[])

    def run_watch(self, **kwargs):
        return watch.watch("hammer", run=True, **kwargs)["items"][0]

    def test_preview_and_repeat(self):
        self.assertEqual(watch.summary("hammer")["status"], "UNKNOWN")
        self.assertEqual(watch.watch("hammer")["items"][0]["planned"], watch.STEPS)
        self.assertFalse(wb.DATA.exists())
        self.execute.assert_not_called()
        self.assertEqual(self.run_watch()["status"], "PASS")
        self.assertEqual(self.run_watch()["completed"], watch.STEPS)
        self.assertEqual(self.execute.call_count, len(watch.STEPS))
        self.change("b", "docs/changes.md")
        self.assertEqual(watch.summary("hammer")["status"], "PENDING")
        self.assertEqual(self.run_watch()["inherited"], "a"*40)
        self.assertEqual(self.execute.call_count, len(watch.STEPS))
        self.change("c", "src/controls.java")
        self.diff.return_value["checks"].append(dict(runner="ScriptedClient", fixture="Controls", triggers=[]))
        self.assertEqual(self.run_watch()["status"], "REVIEW")
        self.assertEqual(self.diff.call_args.kwargs["base"], "b"*40)
        self.assertEqual(self.execute.call_count, 2*len(watch.STEPS))

    def test_failed_attempt_never_advances(self):
        self.run_watch()
        self.change("b", "src/Main.java")
        self.execute.side_effect = ValueError("server failed")
        failed = self.run_watch()
        self.assertEqual(failed["status"], "BLOCKED")
        self.assertEqual(self.run_watch()["attempt"], failed["attempt"])
        self.assertNotEqual(self.run_watch(retry=True)["attempt"], failed["attempt"])
        self.change("c", "src/Other.java")
        self.execute.side_effect = None
        new = self.run_watch()
        self.assertEqual(new["base"], "a"*40)
        self.assertEqual(new["status"], "REVIEW")
        self.assertIn("incomplete attempt", new["gaps"][0])

    def test_lock_and_input_drift(self):
        wb.DATA.mkdir()
        with queue.exclusive(wb.DATA / "watch.lock"):
            self.assertEqual(self.run_watch()["status"], "BLOCKED")
        self.spec["dirty"] = "local"
        self.assertEqual(self.run_watch()["status"], "BLOCKED")
        self.execute.assert_not_called()
        self.spec["dirty"] = None
        with patch.object(queue, "assert_pinned", side_effect=[None, None, ValueError("changed")]):
            item = self.run_watch()
        self.assertEqual((item["status"], item["completed"]), ("BLOCKED", []))
        self.assertEqual(self.execute.call_count, 1)

    def test_scoped_build_does_not_touch_unrelated_queue(self):
        with wb.database() as con:
            other = queue.insert(con, dict(self.spec, resources=["checkout:other"]))
            active = queue.insert(con, dict(self.spec, resources=["checkout:other2"]))
            queue.save(con, queue.lookup(con, active), "RUNNING")
        with patch.object(queue.subprocess, "Popen", side_effect=OSError("worker unavailable")) as spawn:
            result = queue.run(build=self.spec)
        self.assertEqual(list(result.values()), ["FAIL"])
        self.assertEqual(spawn.call_count, 1)
        with wb.database() as con:
            self.assertEqual(queue.lookup(con, other)["state"], "QUEUED")
            self.assertEqual(queue.lookup(con, active)["state"], "RUNNING")
            queue.insert(con, self.spec)
        with self.assertRaisesRegex(ValueError, "scheduled"):
            queue.run(build=self.spec)

    def test_wrong_source_and_stale_receipt(self):
        item = dict(mod="hammer", revision="a"*40, evidence={"full": {"id": "x"}})
        row = dict(mod="hammer", revision="a"*40, source="x", branch="main", outcome="PASS",
                   scenario="field-day-two-player")
        with wb.database() as con:
            wb.append(con, "restart", wb.now(), row, "restart-123")
        self.assertEqual(watch.receipts(item, "two-player", 0, "restart-123"), ["restart-123"])
        with self.assertRaises(ValueError):
            watch.receipts(item, "two-player", 1, "restart-123")
        with self.assertRaises(ValueError):
            watch.receipts(item, "station", 0, "restart-123")
        row["source"] = "other"
        with wb.database() as con:
            wb.append(con, "restart", wb.now(), row, "restart-456")
        with self.assertRaises(ValueError):
            watch.receipts(item, "two-player", 0, "restart-456")

    def test_offline(self):
        self.spec["offline"] = True
        watch.watch("hammer", offline=True)
        self.build.assert_called_with("hammer", "main", "Full", True)
        for step in ("multiplayer", "endurance"):
            self.assertIn("-Offline", watch.command("hammer", step, "a"*32, True))
        self.assertNotIn("-Offline", watch.command("hammer", "station", "a"*32, True))

    def test_allowlist(self):
        for step in ["custom", "station", "two-player"]:
            with self.assertRaises(ValueError):
                watch.command("hammer", step, "x;test")
        self.assertIn("-TwoPlayers", watch.command("hammer", "two-player", "a"*32))
        self.assertIn("-Ticks", watch.command("frenchies", "endurance", "b"*32))


if __name__ == "__main__":
    unittest.main()

"""Use disposable Workbench history. Never launch a server, client or scheduled task."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_nightly as night
import workbench_queue as queue


class NightlyTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(wb, DATA=root, DB=root / "db"))
        self.spec = dict(mod="riverside", revision="a"*40, targets=["pack", "knowledge", "guide-navigation"],
                         branch="main", dirty=None, kind="project", offline=True)

    def test_preview_and_failure_isolation(self):
        with patch.object(night.watch, "watch", side_effect=ValueError("dirty")) as watch, \
                patch.object(night.checks, "integrations", return_value=dict(items=[dict(status="PASS")])) as suites, \
                patch.object(night, "riverside", return_value=dict(status="PASS")) as pack:
            result = night.nightly()
            self.assertTrue(result["blocked"])
            watch.assert_called_once_with(run=False, offline=True, nightly=True)
            suites.assert_called_once_with(run=False, offline=True, development=True)
            pack.assert_called_once_with(False)
            self.assertFalse(wb.DB.exists())
            result = night.nightly(True)
            self.assertEqual(result["standalone"]["reason"], "dirty")
            with wb.database(True) as con:
                self.assertEqual(next(wb.rows(con, "nightly"))["id"], result["id"])

    def test_offline_project_uses_latest_matching_pins_and_holds_failed_attempt(self):
        with patch.object(queue, "request", return_value=self.spec), patch.object(
                night.pilot, "pins", return_value=dict(runner="1")) as pins, patch.object(queue, "run") as run:
            self.assertEqual(night.riverside(False)["status"], "PENDING")
            with wb.database() as con:
                key = queue.insert(con, self.spec, build_pin=night.pilot.identity(pins.return_value))
                queue.save(con, queue.lookup(con, key), "PASS", projectChecks=self.spec["targets"])
            self.assertTrue(night.riverside(True)["reused"])
            pins.return_value = dict(runner="2")
            self.assertEqual(night.riverside(False)["status"], "PENDING")
            with wb.database() as con:
                later = queue.insert(con, self.spec)
                queue.complete(con, queue.lookup(con, later), "FAIL")
            self.assertEqual(night.riverside(True)["status"], "BLOCKED")
            run.assert_not_called()

    def test_missing_station_archive_stops_reuse(self):
        spec = dict(self.spec, mod="hammer", kind="parity", checkout=str(wb.DATA))
        with wb.database() as con:
            source = queue.insert(con, spec)
            queue.save(con, queue.lookup(con, source), "PASS",
                       artifacts={"26.3-fabric": dict(sha512="a"*128)})
        last = dict(revision=spec["revision"], completed=night.watch.STEPS, nightlyPin="pin", verified=True,
                    status="PASS", gaps=[], evidence={"full": dict(id=source)})
        with patch.object(queue, "reusable_parity", return_value={"id": "full"}):
            with self.assertRaisesRegex(ValueError, "station source archive"):
                night.previous_attempt(spec, "pin", last, night.watch.STEPS)

    def test_only_complete_unchanged_watch_skips_and_later_failures_block(self):
        spec = dict(self.spec, mod="frenchies", kind="parity", checkout=str(wb.DATA))
        suite = night.watch.FRENCHIES
        last = dict(mod=spec["mod"], revision=spec["revision"], completed=suite, nightlyPin="pin", verified=True,
                    status="REVIEW", gaps=["missing station"], evidence={})
        with wb.database() as con:
            for step, kind, count in (("explore", "exploration", night.watch.RUNS), ("endurance", "restart", 1)):
                ids = [wb.append(con, kind, wb.now(), dict(mod=spec["mod"], revision=spec["revision"],
                                 outcome="PASS", branch="main", seed=night.watch.SEED+i, ticks=1600,
                                 scenario="frenchies" if step == "explore" else "field-day-endurance")) for i in range(count)]
                last["evidence"][step] = dict(ids=ids)
        self.assertIsNone(night.previous_attempt(spec, "changed", last, suite))
        self.assertIsNone(night.previous_attempt(spec, "pin", dict(last, completed=["full"]), suite))
        with patch.object(queue, "reusable_parity", return_value={"id": "full"}) as receipt:
            result = night.previous_attempt(spec, "pin", last, suite)
            self.assertTrue(result["reused"])
            self.assertEqual(result["gaps"], ["missing station"])
            with wb.database() as con:
                wb.append(con, "restart", wb.now(), dict(mod="frenchies", branch="main", revision=spec["revision"],
                          outcome="FAIL", ticks=1600, scenario="field-day-endurance"))
            self.assertEqual(night.previous_attempt(spec, "pin", last, suite)["status"], "BLOCKED")
            receipt.return_value = None
            self.assertEqual(night.previous_attempt(spec, "pin", last, suite)["status"], "BLOCKED")
        interrupted = dict(last, verified=False)
        self.assertEqual(night.previous_attempt(spec, "pin", interrupted, suite)["status"], "BLOCKED")

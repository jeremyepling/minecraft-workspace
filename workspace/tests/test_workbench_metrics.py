import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_mcp as mcp
import workbench_metrics as metrics


class EfficiencyTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(wb, DATA=root, DB=root / "history.sqlite3"))
        self.start = datetime.now(timezone.utc) - timedelta(hours=1)

    def stamp(self, minute):
        return (self.start + timedelta(minutes=minute)).isoformat()

    def item(self):
        return mcp.call("minecraft_metrics", {"mod":"hammer","days":1})["items"][0]

    def test_empty_and_measured_charges(self):
        self.assertIsNone(self.item()["costUsd"])
        self.assertFalse(wb.DB.exists())
        for value in ["NaN", "-1", "0.0000001", "100000000"]:
            with self.assertRaises(ValueError):
                metrics.record_cost("hammer", "review", "one", value)
        for _ in range(2):
            metrics.record_cost("hammer", "review", "one", "0.002001")
        with self.assertRaises(ValueError):
            metrics.record_cost("hammer", "other", "one", "1")
        metrics.record_cost("hammer", "review", "two", "0.001")
        self.assertEqual(self.item()["agentUsd"], {"review":0.003001})
        with self.assertRaises(ValueError):
            mcp.call("minecraft_metrics", {"days":0})
        with self.assertRaises(ValueError):
            mcp.call("minecraft_metrics", {"usd":"1"})

    def test_repeats_and_inconsistent_attempts_are_distinct(self):
        with wb.database() as con:
            for i, result in enumerate(["PASS","PASS","FAIL","PASS","OPEN","PASS","PASS"]):
                key = "build" + str(i)
                wb.append(con, "parity", self.stamp(i*3), dict(mod="hammer", dirty=i==5, scope="Full",
                    targets=["t"], revision="a" if i!=6 else "b"), key)
                if result != "OPEN":
                    wb.append(con, "finish", self.stamp(i*3+2), dict(outcome=result), "end-"+key)
            for i, outcome in enumerate(["PASS","FAIL:step","UNSTABLE"]):
                wb.append(con,"exploration",self.stamp(i),dict(mod="hammer", scenario="hammer",
                          revision="a", actions=[str(i)], outcome=outcome))
            for i in range(2):
                wb.append(con,"watch",self.stamp(i),dict(mod="hammer", attempt="a", inherited="ref", verified=True))
        row = self.item()
        self.assertEqual((row["builds"], row["buildMinutes"], row["repeatMinutes"]), (6,12,2))
        self.assertEqual([r["id"] for r in row["repeats"]], ["build1"])
        self.assertEqual([r["kind"] for r in row["possibleFlakes"]], ["parity","exploration"])
        self.assertEqual(row["reusedWatches"],["a"])

    def test_junit_requires_a_fresh_executed_case_on_identical_inputs(self):
        folder = wb.DATA / "versions/t/build/test-results/test"
        folder.mkdir(parents=True)
        xml = folder / "TEST-Test.xml"
        for i, state in enumerate(["<failure/>", "<skipped/>", "", ""]):
            key = "parity" + str(i)
            with wb.database() as con:
                wb.append(con, "parity", self.stamp(i), dict(mod="hammer", dirty=None, scope="Full",
                    targets=["t"], revision="a", checkout=str(wb.DATA)), key)
            xml.write_text('<testsuite><testcase classname="Test" name="brush">' + state + '</testcase></testsuite>')
            metrics.observe_junit(key, 9999999999999 if i == 2 else 0)
            with wb.database() as con:
                wb.append(con, "finish", self.stamp(i+1), dict(outcome="FAIL" if not i else "PASS"), "end-"+key)
            signals = [r for r in self.item()["possibleFlakes"] if r["kind"] == "JUnit"]
            self.assertEqual(len(signals), int(i == 3))
        self.assertEqual(signals[0]["outcomes"], {"FAIL":"parity0", "PASS":"parity3"})
        self.assertEqual(signals[0]["check"], "t / Test.brush")

    def test_lead_times_keep_original_start_and_ignore_duplicate_closures(self):
        with wb.database() as con:
            for minute, stage in [(-2000,"active"),(1,"review"),(2,"done"),(3,"done"),(5,"active"),(9,"done")]:
                wb.append(con,"feature",self.stamp(minute),dict(mod="hammer",branch="feature/new",stage=stage))
        row = self.item()
        self.assertEqual([d["minutes"] for d in row["deliveries"]],[2002,4])
        self.assertEqual(row["medianLeadMinutes"],1003)

import hashlib
import json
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

    def test_dashboard_separates_blockers_and_skips_dead_waiters(self):
        directory = wb.DATA / "memory"
        directory.mkdir()
        item = dict(id="a", kind="Build", event="waiting", utc=self.stamp(1), reason="shared resource",
                    checkouts=["hammer/main"], resource="hammer/main", owner=dict(id="b", kind="Build"))
        trace = directory / "a.jsonl"
        trace.write_text(json.dumps(item) + "\n")
        self.assertTrue(metrics.contention()[0]["active"])
        with patch.object(wb, "launcher_exited", return_value=True):
            self.assertEqual(metrics.contention(), [])
        with trace.open("a") as f:
            for event in [dict(item, utc=self.stamp(2), reason="memory", owner=None),
                          dict(item, utc=self.stamp(4), event="admitted")]:
                f.write(json.dumps(event) + "\n")
        second, first = metrics.contention()
        self.assertFalse(first["active"])
        self.assertEqual((first["owner"]["id"], first["mod"], first["seconds"]), ("b", "hammer", 60))
        self.assertEqual((second["reason"], second["seconds"]), ("memory", 120))

    def test_missing_end_is_only_interrupted_for_a_known_dead_launcher(self):
        import os
        import subprocess
        stamp = wb.now()
        self.assertFalse(wb.launcher_exited(os.getpid(), stamp))
        self.assertFalse(wb.launcher_exited(None, stamp))
        child = subprocess.Popen([sys.executable, "-B", "-c", "pass"])
        pid = child.pid
        child.wait(timeout=15)
        del child
        self.assertTrue(wb.launcher_exited(pid, stamp))
        for event, expected in [("waiting", "interrupted"), ("admitted", "interrupted"),
                                ("timeout", "timeout"), ("error", "error"), ("returned", "returned")]:
            self.assertEqual(metrics.launcher_outcome(dict(event=event, utc=stamp, pid=pid)), expected)
        self.assertEqual(metrics.launcher_outcome(dict(event="waiting", utc=stamp)), "open")

    def stamp(self, minute):
        return (self.start + timedelta(minutes=minute)).isoformat()

    def item(self):
        return mcp.call("minecraft_metrics", {"mod":"hammer","days":1})["items"][0]

    def test_commit_trial_uses_admission_only_and_excludes_leases(self):
        folder = wb.DATA / "memory"
        folder.mkdir(parents=True, exist_ok=True)
        def trace(name, free, minute=1, reserve=0, request=0):
            values = dict(kind="ScriptedClient", utc=self.stamp(minute), event="admitted",
                          policy="pack-only", reservedGiB=reserve, requestedGiB=request, freeCommitGiB=free)
            events = [dict(values, event="waiting", freeCommitGiB=1), values,
                      dict(values, event="error", minFreeCommitGiB=0.01, runMs=50)]
            (folder / (name + ".jsonl")).write_text("".join(json.dumps(e) + "\n" for e in events))
        trace("below", 7.99, minute=0)
        trace("equal", 8)
        trace("active", 1, reserve=12)
        trace("pack", 1, request=14)
        trace("boundary", 0.01, minute=2)
        trace("missing", None)
        trial = metrics.commit_trial(self.stamp(0), self.stamp(2))
        self.assertEqual((trial["starts"], trial["wouldPause"], trial["excluded"]), (2, 1, 2))
        self.assertEqual(trial["unavailable"], ["missing"])
        self.assertEqual(trial["items"][1]["traces"], ["below"])
        self.assertEqual(trial["items"][1]["outcomes"], {"error": 1})
        self.assertFalse(wb.DB.exists())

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

    def test_jar_matches_are_verified_per_target_and_advisory_only(self):
        import workbench_queue as queue
        sha = hashlib.sha512(b"jar").hexdigest()
        archive = queue.artifact_path(sha)
        archive.parent.mkdir()
        archive.write_bytes(b"jar")
        target = "26.3-fabric"
        with wb.database() as con:
            for rev, loader, dirty in [("first", target, None), ("same", target, None),
                                       ("dirty", target, "edit"), ("other", "26.3-neoforge", None)]:
                spec = dict(mod="hammer", kind="parity", revision=rev, targets=[loader], dirty=dirty)
                job = queue.lookup(con, queue.insert(con, spec))
                queue.save(con, job, "PASS", artifacts={loader: dict(sha512=sha)})
                wb.append(con, "integration", wb.now(), dict(status="PASS", suite="lights",
                          revisions={"hammer":rev}, target=loader))
        match, = self.item()["jarMatches"]
        self.assertEqual((match["before"], match["after"], match["target"]), ("first", "same", target))
        self.assertTrue(match["advisoryOnly"])
        self.assertEqual(match["repeatedSuites"][0]["suite"], "lights")
        self.assertEqual(self.item()["repeatPasses"], 0)
        with wb.database() as con:
            wb.append(con, "integration", wb.now(), dict(status="RUNNING", suite="lights",
                      revisions={"hammer":"same"}, target=target))
        self.assertEqual(self.item()["jarMatches"][0]["repeatedSuites"], [])
        archive.write_bytes(b"corrupt")
        self.assertFalse(self.item()["jarMatches"])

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

    def test_integrations_keep_retries_separate_from_input_changes_and_open_attempts(self):
        with wb.database() as con:
            def add(minute, key, attempt, status, **fields):
                wb.append(con, "integration", self.stamp(minute), dict(
                    mod="florafauna", revisions={"florafauna":"a","hammer":"b"}, key=key,
                    target="26.3-fabric", suite="companions", log=str(wb.DATA/attempt/"run.log"),
                    status=status, **fields))
            add(-2000, "old", "old1", "FAIL")
            add(0, "old", "old2", "PASS")
            add(1, "same", "one", "RUNNING")
            add(2, "same", "one", "FAIL", failure="hammer:case at tick 51")
            add(3, "same", "two", "FAIL")
            add(4, "same", "three", "PASS")
            add(5, "same", "three", "PASS")
            add(6, "same", "four", "RUNNING")
            add(7, "stale", "pin", "FAIL", reason="Build inputs changed. Enqueue a new attempt.")
            add(8, "stale", "new", "PASS")
            add(9, "other-renderer", "native", "FAIL")
            add(10, "other-provider", "sodium", "PASS")
        mixed, = self.item()["possibleFlakes"]
        self.assertEqual((mixed["kind"], mixed["revision"], mixed["key"]), ("integration","b","same"))
        self.assertEqual([x["id"] for x in mixed["attempts"]], ["one","two","three"])
        self.assertEqual(mixed["attempts"][0]["failure"], "hammer:case at tick 51")
        self.assertEqual(mixed["outcomes"], {"FAIL":"two","PASS":"three"})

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

    def test_memory_history_keeps_policies_separate_and_recovers_open_trace(self):
        folder = wb.DATA / "memory"
        folder.mkdir()

        def trace(name, begin, finish=None, **tags):
            events = [dict(utc=self.stamp(begin), event="admitted", kind="Build",
                           requestedGiB=0, checkouts=["hammer"], **tags)]
            if finish:
                events.append(dict(events[0], utc=self.stamp(finish), event="returned", memoryWaitMs=650,
                                   resourceWaitMs=90, minFreeRamGiB=5.25, minFreeCommitGiB=8))
            (folder / (name + ".jsonl")).write_text("".join(json.dumps(e) + "\n" for e in events))

        trace("legacy", 1, 6, keepCommitGiB=8)
        trace("current", 3, 9, policy="pack-only")
        trace("running", 5, policy="pack-only")
        trace("expired", -3000, -2000)
        (folder / "broken.jsonl").write_text("{")
        (folder / "running.csv").write_text(
            "utc,freeRamBytes,freeCommitBytes,totalRamBytes,commitLimitBytes\n"
            f"{self.stamp(7)},{2**30},{5*2**30},{32*2**30},{64*2**30}\n"
            f"{self.stamp(8)},{3*2**30},{2*2**30},{32*2**30},{64*2**30}\npartial,0,0")
        report = metrics.memory_stats(1, runs=True)
        self.assertEqual(report["peakConcurrentChecks"], 3)
        self.assertEqual(report["unreadable"], ["broken"])
        current, old = report["items"]
        self.assertEqual(old["policy"], "with-margins")
        self.assertEqual(old["checks"], 1)
        self.assertEqual(current["outcomes"], {"returned": 1, "open": 1})
        self.assertEqual(current["minFreeRamGiB"], 1)
        self.assertEqual(current["minFreeCommitGiB"], 2)
        self.assertEqual(current["minFreeCommitGiBTrace"], "running")
        self.assertEqual(current["memoryWaitMs"], 650)
        self.assertEqual(current["resourceWaitMs"], 90)
        self.assertEqual(current["runs"][0]["lastSeen"], self.stamp(8))
        self.assertNotIn("runs", metrics.memory_stats()["items"][0])
        with self.assertRaises(ValueError):
            metrics.memory_stats(0)

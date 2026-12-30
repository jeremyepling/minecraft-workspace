import hashlib
from pathlib import Path
import sys
import tempfile
import zipfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_benchmark as bench
import workbench_evidence as evidence
import workbench_maintenance as maintenance
import workbench_mcp as mcp
import workbench_regression as regression


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        data = Path(root.name)
        self.enterContext(patch.multiple(wb, DATA=data, DB=data / "history.sqlite3"))

    def profile(self, run, host="pc", **updates):
        metrics = dict(tickMs=0.2, heapMiB=190, flushMs=120)
        metrics.update(updates)
        return evidence.record("benchmark", dict(mod="hammer", target="26.3-fabric",
                 revision="e"*40, run=run, setup=dict(host=host), scenario="test", metrics=metrics))["id"]

    def test_reference_is_fixed_and_context_matters(self):
        first = self.profile("first")
        base = regression.reference(first, "observed")
        self.assertEqual(regression.evaluate(first)["status"], "REFERENCE")
        self.assertEqual(regression.evaluate(self.profile("second", "other"))["status"], "INCOMPATIBLE")
        self.assertEqual(regression.evaluate(self.profile("third", tickMs=.24))["status"], "PASS")
        for k, v in dict(tickMs=.26, heapMiB=250, flushMs=154).items():
            key = self.profile(k, **{k: v})
            result = regression.evaluate(key)
            self.assertTrue(result["metrics"][k]["exceeded"])
            self.assertEqual(result["status"], "REVIEW")
            self.assertEqual(result["source"], first)
            self.assertEqual(result, regression.evaluate(key))
        self.assertEqual(mcp.call("minecraft_history", {"kind":"regressions"})["total"], 5)
        with self.assertRaises(ValueError):
            regression.reference(first, "invalid", percent=float("nan"), replace=base["id"])
        with self.assertRaises(ValueError):
            regression.evaluate(self.profile("empty", heapMiB=0))

    def test_only_used_heap_and_complete_warmed_windows(self):
        stats = "S0U S1U EU OU MU\n0 256 512 256 999999"
        self.assertEqual(bench.heap_mib(stats), 1)
        with self.assertRaises(ValueError):
            bench.heap_mib(stats.replace("512", "nan"))
        commands = []
        rates = iter([1, 1] + [2000]*10)
        def wait(marker):
            return marker + str(next(rates)) + " ticks per second" if marker.startswith("Sprint") else marker
        with patch.object(bench.subprocess, "check_output", return_value=stats):
            measurements = bench.measure(1, commands.append, wait)
        self.assertEqual([m["tickMs"] for m in measurements], [0.5]*10)
        self.assertEqual(commands.count("save-all flush"), 12)

    def test_line_endings_require_both_exact_local_hashes(self):
        path = wb.HOME / "worlds/field-day.json"
        lf = path.read_bytes().replace(b"\r\n", b"\n")
        a, b = [dict(recipe=hashlib.sha256(content).hexdigest(), host="pc")
                for content in (lf, lf.replace(b"\n", b"\r\n"))]
        self.assertTrue(regression.matched_workload(a, b))
        self.assertFalse(regression.matched_workload(a, dict(b, host="other")))
        self.assertFalse(regression.matched_workload(a, dict(b, recipe="c"*64)))
        self.assertFalse(regression.matched_workload(a, dict(b, java="changed")))


class MaintenanceTest(unittest.TestCase):
    def setUp(self):
        self.rev = "c"*40
        self.source = "1"*32
        self.row = dict(mod="hammer", revision=self.rev, builds={"26.3-fabric":"PASS"},
                        targets=["26.3-fabric"], twoPlayerGameTest="PASS")
        self.data = dict(coverage=[self.row], queue=[dict(mod="hammer", kind="parity", state="PASS",
                         spec=dict(revision=self.rev, dirty=None), id=self.source,
                         artifacts={"26.3-fabric":{}})], explorations=[], restarts=[], baselines=[],
                         benchmarks=[], regressions=[])

    def test_latest_clean_receipts_only_and_no_execution(self):
        self.data["restarts"] = [dict(mod="hammer", revision="old", players=2, outcome="PASS", scenario="two")]
        ranked = maintenance.rank(self.data)
        self.assertIn("-TwoPlayers", ranked[0]["command"])
        self.assertIn(self.source, ranked[0]["command"])
        self.data["maintenance"] = ranked
        with patch.object(wb, "snapshot", return_value=self.data):
            self.assertEqual(mcp.call("minecraft_maintenance", {"mod":"hammer"})["next"], ranked[0])
            with self.assertRaises(ValueError):
                mcp.call("minecraft_maintenance", {"command":"run"})
        self.row["revision"] += "+dirty"
        only, = maintenance.rank(self.data)
        self.assertIsNone(only["command"])

    def test_patch_context_preserves_exact_restart_and_checks_archive_and_prior_receipt(self):
        import workbench_queue as queue
        target = maintenance.TARGET
        with tempfile.TemporaryDirectory() as tmp, patch.object(wb, "DATA", Path(tmp)):
            def archive(version, code=b"test", extra=False):
                path = Path(tmp) / "temp.jar"
                with zipfile.ZipFile(path, "w") as jar:
                    jar.writestr("fabric.mod.json", '{"id": "hammer", "version": "' + version + '"}')
                    jar.writestr("case.class", code)
                    if extra:
                        jar.writestr("unexpected", b"")
                sha = hashlib.sha512(path.read_bytes()).hexdigest()
                dest = queue.artifact_path(sha)
                dest.parent.mkdir(exist_ok=True)
                path.replace(dest)
                return dict(name=f"hammer-{target}-{version}.jar", sha512=sha)
            before, after = archive("1.0.0"), archive("1.0.1")
            job = self.data["queue"][0]
            job["artifacts"][target] = after
            self.data["queue"].append(dict(job, id="old", spec=dict(revision="old", dirty=None),
                                           artifacts={target: before}))
            run = dict(mod="hammer", modId="hammer", revision="old", outcome="PASS", players=2,
                       id="restart-abc", target=target, source="old", jars={before["name"]:before["sha512"]})
            self.data["restarts"] = [run]
            first = maintenance.rank(self.data)[0]
            self.assertIn("restart-abc", first["reason"])
            self.assertIn("-TwoPlayers", first["command"])
            job["artifacts"][target] = archive("1.0.1", extra=True)
            self.assertNotIn("restart-abc", maintenance.rank(self.data)[0]["reason"])
            job["artifacts"][target] = archive("1.0.1", b"edited")
            self.assertNotIn("restart-abc", maintenance.rank(self.data)[0]["reason"])
            job["artifacts"][target] = after
            run["jars"] = {}
            self.assertNotIn("restart-abc", maintenance.rank(self.data)[0]["reason"])
            run["jars"] = {before["name"]:before["sha512"]}
            queue.artifact_path(after["sha512"]).write_bytes(b"damaged")
            self.assertNotIn("restart-abc", maintenance.rank(self.data)[0]["reason"])

    def test_no_duplicate_build_or_false_clear(self):
        self.row["builds"] = {}
        self.data["queue"][0]["state"] = "RUNNING"
        ranked = maintenance.rank(self.data)
        self.assertEqual(ranked[0]["command"], maintenance.CLI+"queue list")
        self.assertFalse(any("-SourceId" in (r["command"] or "") for r in ranked))
        self.data["restarts"] = [dict(mod="hammer", revision=self.rev, players=2, scenario="two",
                                      outcome="FAIL", failure="lost item", id="receipt")]
        self.assertEqual(maintenance.rank(self.data)[0]["source"], "receipt")
        self.data["restarts"].insert(0, dict(self.data["restarts"][0], outcome="PASS", id="new"))
        self.assertFalse(any(r["source"] == "receipt" for r in maintenance.rank(self.data)))

    def test_only_current_reference_and_revision_raise_alert(self):
        self.data["baselines"] = [dict(mod="hammer", group=["capture","hammer","target","wheel","camera"], id="ref")]
        result = dict(mod="hammer", revision=self.rev, status="REVIEW", baseline="ref", id="delta")
        self.data["regressions"] = [result]
        self.assertEqual(maintenance.rank(self.data)[0]["source"], "delta")
        for changes in [dict(revision="old"), dict(baseline="retired")]:
            self.data["regressions"] = [dict(result, **changes)]
            self.assertFalse(any(r["source"] == "delta" for r in maintenance.rank(self.data)))

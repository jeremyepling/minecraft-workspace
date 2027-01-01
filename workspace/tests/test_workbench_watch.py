import os
import sys
import subprocess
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
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True)
        home = root / "workspace"
        home.mkdir()
        data = home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=home, DATA=data, DB=data / "history.sqlite3"))
        path = root / "hammer/main"
        path.mkdir(parents=True)
        self.spec = dict(mod="hammer", checkout=str(path), revision="a"*40, targets=["1.21.1-neoforge"],
                         kind="parity", resources=["checkout:hammer"], branch="main", dirty=None, scope="Full",
                         offline=False)
        self.build = self.enterContext(patch.object(queue, "build_spec",
            side_effect=lambda mod, branch, scope, offline: dict(self.spec, scope=scope, offline=offline)))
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
        self.assertEqual(self.execute.call_count, len(watch.STEPS)+2)
        self.assertEqual(self.run_watch()["planned"], ["iterate","explore"])
        self.assertEqual(self.run_watch()["targets"], ["1.21.1-neoforge"])
        self.assertEqual(self.run_watch(full=True)["completed"], watch.STEPS)
        self.assertEqual(self.execute.call_count, 2*len(watch.STEPS)+2)

    def test_select_only_relevant_headless_checks(self):
        for mod, path, expected in [
                ("hammer","src/main/resources/assets/hammer/textures/item/hammer.png", ["iterate"]),
                ("frenchies","src/main/java/Courier.java", ["iterate","endurance"]),
                ("florafauna","src/main/java/StorageAnchor.java", ["full","explore","station","two-player"]),
                ("builders-workshop","src/main/java/UndoJournal.java", ["iterate","multiplayer"]),
                ("hammer","versions/26.4.1-neoforge/gradle.properties", watch.STEPS),
                ("frenchies","gradle/providers.json", watch.FRENCHIES)]:
            self.assertEqual(watch.select_steps(mod,{path})[0],expected)
        self.run_watch()
        self.change("b","docs/media/play.gif")
        self.assertEqual(self.run_watch()["planned"],[])
        self.change("c","gradle.properties")
        with patch.object(watch,"version_only",return_value=True):
            self.assertEqual(self.run_watch()["planned"],[])
        self.change("d","gradle.properties")
        with patch.object(watch,"version_only",return_value=False):
            self.assertEqual(self.run_watch()["planned"],watch.STEPS)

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

    def test_ci_inherits_and_promoted_cases_run_even_without_code_changes(self):
        self.run_watch()
        self.execute.reset_mock()
        self.change("b", ".github/workflows/build.yml")
        inherited = self.run_watch()
        self.assertEqual(inherited["inherited"], "a"*40)
        self.execute.assert_not_called()
        with patch("workbench_explore.corpus_hash", return_value="new"):
            self.assertEqual(watch.summary("hammer")["status"], "PENDING")
            self.assertEqual(self.run_watch()["completed"], ["explore"])
            self.assertEqual(self.run_watch()["status"], "PASS")
            self.execute.assert_called_once()
            self.change("c", ".github/actions/build/action.yml")
            self.assertEqual(self.run_watch()["planned"], ["iterate"])
        self.change("d", ".github/workflows/build.yml")
        self.diff.return_value["unmapped"].append("versions/target.gradle")
        self.assertEqual(self.run_watch()["planned"], watch.STEPS)

    def test_equivalent_parity_reuses_only_build_never_gameplay_or_release_evidence(self):
        self.run_watch()
        self.execute.reset_mock()
        root = Path(self.spec["checkout"])
        self.enterContext(patch.dict(os.environ, {k:v for k,v in os.environ.items() if not k.startswith("GIT_")},
                                     clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        def git(*args):
            return subprocess.check_output(["git", "-C", str(root), "-c", "user.name=Test", "-c",
                "user.email=test@example.invalid", "-c", "commit.gpgSign=false", *args], text=True).strip()
        git("init", "-q", "-b", "main")
        (root / "Hammer.java").write_text("code")
        git("add", ".")
        git("commit", "-qm", "tested")
        tested = git("rev-parse", "HEAD")
        with wb.database() as con:
            wb.append(con, "parity", wb.now(), dict(self.spec, revision=tested), "test")
            wb.append(con, "finish", wb.now(), dict(outcome="PASS", counts={"1.21.1-neoforge":5}), "end-test")
        def commit(name):
            (root / name).write_text("change")
            git("add", ".")
            git("commit", "-qm", "candidate")
            self.change("b", "src/Controls.java")
            self.spec["revision"] = self.diff.return_value["revision"] = git("rev-parse", "HEAD")
        commit("README.md")
        self.assertNotIn("reuse", watch.plan(self.spec, False, full=True))
        self.assertNotIn("reuse", watch.plan(self.spec, True))
        preview = watch.plan(self.spec, False)
        self.assertTrue(preview["reuse"]["equivalent"])
        self.assertEqual(preview["completed"], [])
        self.assertEqual(self.run_watch()["evidence"]["iterate"]["parityId"], "test")
        self.assertEqual([c.args[2] for c in self.execute.call_args_list], ["explore"])
        with wb.database(True) as con:
            self.assertEqual([r["revision"] for r in wb.history(con)], [tested])
        commit("Hammer.java")
        self.assertNotIn("reuse", watch.plan(self.spec, False))

    def test_restart_needs_intact_cached_jar_even_when_revision_matches(self):
        import hashlib
        self.spec["modId"] = "hammer"
        self.spec["targets"].append("26.3-fabric")
        (Path(self.spec["checkout"]) / "gradle.properties").write_text("mod_version=1.2.3")
        checksum = hashlib.sha512(b"jar").hexdigest()
        file = queue.artifact_path(checksum)
        file.parent.mkdir(parents=True)
        file.write_bytes(b"jar")
        with wb.database() as con:
            key = queue.insert(con, self.spec)
            queue.save(con, queue.lookup(con, key), "PASS", artifacts={"26.3-fabric":
                       dict(name="hammer-26.3-fabric-1.2.3.jar", sha512=checksum)})
            wb.append(con, "parity", wb.now(), dict(self.spec, queueId=key), "test")
            wb.append(con, "finish", wb.now(), dict(outcome="PASS", counts={"1.21.1-neoforge":1, "26.3-fabric":1}), "end-test")
        self.assertEqual(watch.plan(self.spec, False)["reuse"]["id"], key)
        file.write_bytes(b"bad")
        self.assertNotIn("reuse", watch.plan(self.spec, False))

    def test_lock_and_input_drift(self):
        wb.DATA.mkdir()
        with queue.exclusive(wb.DATA / ("watch-" + self.spec["mod"] + ".lock")):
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

    def test_batch_maps_results_by_insertion_order_and_isolates_failure(self):
        def prepared(mod, *args):
            spec = dict(self.spec, mod=mod, resources=["checkout:"+mod])
            item = watch.empty(mod,spec["revision"],"PENDING")
            item["planned"] = ["full","explore"]
            return item,spec

        jobs = {k*32:"FAIL" if k=="c" else "PASS" for k in "dcba"}
        with patch.object(watch, "prepare", side_effect=prepared), patch.object(queue, "assert_pinned"), \
                patch.object(queue, "run", return_value=jobs):
            items = watch.watch(run=True)["items"]
        self.assertEqual([i["evidence"]["full"]["id"] for i in items], list(jobs))
        self.assertEqual([i["status"] for i in items], ["PASS","BLOCKED","PASS","PASS"])
        self.assertFalse(items[1]["completed"])
        self.assertEqual(self.execute.call_count, 3)

    def test_wrong_source_and_stale_receipt(self):
        item = dict(mod="hammer", revision="a"*40, planned=["iterate"], evidence={"iterate": {"id": "x"}})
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

    def test_benchmarks_remain_explicit_even_after_passing_parity(self):
        self.change("d","src/main/MalletMeasure.java")
        self.diff.return_value.update(checks=[dict(runner="Benchmark",fixture="PreviewBenchmark",
            triggers=["src/main/MalletMeasure.java"],assertion="Check terrain reads")])
        item = self.run_watch()
        self.assertEqual(item["status"], "REVIEW")
        self.assertIn("Review Benchmark PreviewBenchmark separately.", item["gaps"])
        self.assertEqual(item["recommendations"][0]["assertion"], "Check terrain reads")


if __name__ == "__main__":
    unittest.main()

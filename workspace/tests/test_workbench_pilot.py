import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_flow as flow
import workbench_integrations as checks
import workbench_pilot as pilot
import workbench_queue as queue


class PilotTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(wb, HOME=self.root, DATA=self.root, DB=self.root / "db"))
        self.spec = dict(kind="parity", mod="builders-workshop", checkout=str(self.root), modId="block_and_brush",
                         targets=["1.21.1-fabric", pilot.FAST], scope="Full", branch="feature/lens",
                         dirty=None, offline=True, revision="a"*40, resources=["checkout:workshop"])
        self.plan = dict(checks=[dict(assertion="Restore color")], targets=self.spec["targets"], scope="Full")
        self.assessment = dict(items=[], passed=True, base="b"*40, revision=self.spec["revision"])
        self.enterContext(patch.object(flow.analysis, "regress", return_value=self.plan))
        self.enterContext(patch.object(queue, "build_spec", return_value=self.spec))
        self.change = self.enterContext(patch.object(pilot.changes, "change", return_value=self.assessment))
        self.pins = self.enterContext(patch.object(pilot, "pins", return_value=dict(build=self.spec, runner="one")))
        self.work = dict(self.spec, initialRevision=self.spec["revision"])
        with wb.database() as con:
            for key in ["flow-1", "flow-2"]:
                wb.append(con, "workflow", wb.now(), self.work, key)

    def submit(self, key="flow-1"):
        return flow.submit(key, offline=True)

    def test_main_defaults_to_graph_and_drain_finishes_only_once(self):
        self.spec["branch"] = "main"
        with wb.database() as con:
            wb.append(con, "workflow", wb.now(), dict(self.work,branch="main"), "flow-main")
        one = self.submit("flow-main")
        self.change.assert_not_called()
        self.assertTrue(one["pilot"]["first"])
        with wb.database() as con:
            self.assertEqual(list(pilot.outstanding(con)), [])
            for key in (one["pilot"]["first"], one["queueId"]):
                queue.complete(con, queue.lookup(con, key), "PASS")
        receipt = dict(id="exact",queueId=one["queueId"])
        with patch.object(queue, "reusable_parity", return_value=receipt), patch.object(queue, "run") as launch:
            self.assertTrue(pilot.finish_pending()[0]["passed"])
            self.assertEqual(pilot.finish_pending(), [])
            launch.assert_not_called()
        self.change.assert_not_called()

    def test_cli_defaults_and_override(self):
        import argparse
        parser = argparse.ArgumentParser()
        flow.commands(parser.add_subparsers(dest="action"))
        for flags, mode in [([],None),(["--inline"],False),(["--parallel"],True),(["--pilot"],True)]:
            self.assertIs(parser.parse_args(["workflow","submit","flow",*flags]).pilot,mode)

    def test_all_standalone_mods_and_pack_client(self):
        for mod in ("hammer", "florafauna", "builders-workshop", "frenchies", "brine"):
            with self.subTest(mod=mod):
                self.change.reset_mock()
                self.spec["mod"] = mod
                graph = pilot.graph(self.spec, self.plan)
                self.assertTrue(graph["firstPin"])
                if mod == "brine":
                    self.change.assert_not_called()
                    self.assertFalse(graph["inputs"]["integrations"]["checks"])
                else:
                    self.change.assert_called_once()

    def test_native_receipt_never_counts_as_parity_and_newer_failure_blocks(self):
        import workbench_projects as projects
        self.spec.update(kind="project", mod="riverside", targets=projects.CHECKS["riverside"])
        with patch.object(queue, "request", return_value=self.spec), patch.object(queue, "reusable_parity") as parity:
            one = self.submit()
            self.assertIsNone(one["pilot"]["first"])
            self.assertEqual(self.submit("flow-2")["queueId"], one["queueId"])
            key = one["queueId"]
            with wb.database() as con:
                job = queue.lookup(con, key)
                queue.save(con, job, "RUNNING")
            with self.assertRaises(ValueError):
                queue.worker(key, "pass")
            queue.worker(key, "checked")
            queue.worker(key, "pass")
            with patch.object(queue, "run", return_value={key:"PASS"}):
                actual = pilot.execute(one["id"])
            self.assertTrue(actual["passed"], actual)
            self.assertNotIn("parityId", actual)
            with wb.database() as con:
                self.assertEqual(pilot.progress(con, one, None)["status"], "PASS")
                retry = queue.insert(con, self.spec)
                queue.complete(con, queue.lookup(con, retry), "FAIL")
                self.assertNotEqual(pilot.progress(con, one, None)["status"], "PASS")
            parity.assert_not_called()
            self.change.assert_not_called()

    def test_only_named_optional_fixtures_may_skip(self):
        import workbench_projects as projects
        text = "case A ... skipped 'optional fixture: missing lab'\nRan 2 tests in 0.1s\nOK (skipped=1)"
        projects.test_summary("sample", text)
        for invalid in (text.replace("optional fixture: ", ""), text.replace("2 tests", "1 test"),
                        text.replace("OK", "FAILED"), text.replace("skipped=1", "skipped=2")):
            with self.assertRaises(ValueError):
                projects.test_summary("sample", invalid)

    def test_join_concurrent_work_and_block_failed_dependency(self):
        one = self.submit()
        first, full = one["pilot"]["first"], one["queueId"]
        self.assertFalse(any(c.kwargs.get("run") for c in self.change.call_args_list))
        with wb.database() as con:
            other = queue.insert(con, dict(self.spec, mod="frenchies", resources=["checkout:frenchies"]))
        with wb.database() as con:
            self.assertEqual(queue.admit(con, set())[0], [first, other])
            self.assertEqual(queue.lookup(con, first)["spec"]["targets"], [pilot.FAST])
            self.assertEqual(queue.lookup(con, full)["spec"]["targets"], self.spec["targets"])
        self.assertEqual(self.submit("flow-2")["pilot"], one["pilot"])
        with wb.database() as con:
            self.assertEqual(len(list(wb.queue_rows(con))), 3)
            queue.complete(con, queue.lookup(con, first), "FAIL")
        with wb.database() as con:
            self.assertEqual(queue.admit(con, {other})[2], [full])
            self.assertEqual(queue.lookup(con, full)["state"], "BLOCKED")
        self.assertFalse(pilot.execute(one["id"])["passed"])

    def test_early_build_dispatches_only_first_and_reuses_intact_iteration(self):
        quick = dict(self.spec, scope="Iterate", targets=[pilot.FAST])
        checksum = hashlib.sha512(b"archive").hexdigest()
        jar = queue.artifact_path(checksum)
        jar.parent.mkdir(parents=True)
        jar.write_bytes(b"archive")
        with wb.database() as con:
            first = queue.insert(con, quick, build_pin=pilot.identity(self.pins.return_value))
            queue.save(con, queue.lookup(con, first), "PASS", artifacts={pilot.FAST: dict(sha512=checksum)})
            wb.append(con, "parity", wb.now(), dict(quick, queueId=first), "iteration")
            wb.append(con, "finish", wb.now(), dict(outcome="PASS", counts={pilot.FAST: 3}), "end-iteration")
        one = self.submit()
        self.assertEqual(one["pilot"]["first"], first)
        with patch.object(queue, "run", return_value={first:"PASS"}) as dispatch:
            self.assertEqual(pilot.early_build(one["id"]), first)
            dispatch.assert_called_once_with(selected=[first])
            jar.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "archived jar"):
                pilot.early_build(one["id"])
        with wb.database() as con:
            full = queue.lookup(con, one["queueId"])
            self.assertEqual(full["state"], "QUEUED")
            queue.complete(con, full, "CANCELLED")
        self.assertNotEqual(self.submit("flow-2")["pilot"]["first"], first)

    def test_worker_crash_cannot_promote_full(self):
        one = self.submit()
        with wb.database() as con:
            first, = queue.admit(con, set())[0]
        queue.job_dir(first).mkdir(parents=True)
        with wb.database() as con:
            self.assertEqual(queue.admit(con, set()), ([], [first], [one["queueId"]]))

    def test_pilot_does_not_jump_unrelated_writer(self):
        with wb.database() as con:
            prior = queue.insert(con, dict(self.spec, revision="d"*40))
        one = self.submit()
        with self.assertRaisesRegex(ValueError, "precedes"):
            queue.run(selected=[one["pilot"]["first"], one["queueId"]])
        with wb.database(True) as con:
            self.assertEqual(queue.lookup(con, prior)["state"], "QUEUED")

    def test_drift_runner_provider_or_new_tip_stops_before_dispatch(self):
        one = self.submit()
        with patch.object(queue, "run") as run:
            self.pins.return_value["runner"] = "two"
            self.assertFalse(pilot.execute(one["id"])["passed"])
            self.pins.return_value["runner"] = "one"
            self.assessment["items"] = [dict(suite="storage", target=pilot.FAST, key="changed")]
            self.assertFalse(pilot.execute(one["id"])["passed"])
            self.assessment.update(items=[], revision="f"*40)
            self.assertFalse(pilot.execute(one["id"])["passed"])
            run.assert_not_called()

    def test_reuse_requires_live_receipt_and_does_not_run_passed_cases(self):
        with wb.database() as con:
            previous = queue.insert(con, self.spec, build_pin=pilot.identity(self.pins.return_value))
            queue.complete(con, queue.lookup(con, previous), "PASS")
        receipt = dict(id="clean", queueId=previous)
        with patch.object(queue, "reusable_parity", return_value=receipt) as latest:
            one = self.submit()
            self.assertEqual(one["parityId"], "clean")
            with wb.database(True) as con:
                self.assertEqual(pilot.progress(con, one, self.assessment)["status"], "PENDING")
            with patch.object(queue, "run") as run:
                self.assertTrue(pilot.execute(one["id"])["passed"])
                run.assert_not_called()
            with wb.database(True) as con:
                self.assertEqual(pilot.progress(con, one, self.assessment)["status"], "PASS")
                latest.return_value = None
                self.assertNotEqual(pilot.progress(con, one, self.assessment)["status"], "PASS")
            self.assertFalse(any(c.kwargs.get("run") for c in self.change.call_args_list))

    def test_newer_failure_during_integration_cannot_finish_green(self):
        one = self.submit()
        receipt = dict(id="parity", queueId=one["queueId"])
        with patch.object(queue, "run", return_value={one["queueId"]: "PASS"}), \
                patch.object(queue, "reusable_parity", side_effect=[receipt, None]):
            result = pilot.execute(one["id"])
        self.assertFalse(result["passed"])
        self.assertIn("changed during integration", result["reason"])

    def test_worker_refuses_runner_drift_even_under_ordinary_dispatch(self):
        one = self.submit()
        with wb.database() as con:
            first, = queue.admit(con, set())[0]
        self.pins.return_value["runner"] = "two"
        with self.assertRaises(queue.Superseded):
            queue.worker(first, "start")
        with wb.database() as con:
            self.assertEqual(queue.lookup(con, first)["state"], "SUPERSEDED")
            self.assertEqual(queue.admit(con, set())[2], [one["queueId"]])

    def test_replay_does_not_infer_pass_from_scheduled_targets(self):
        one = self.submit()
        with wb.database() as con:
            queue.complete(con, queue.lookup(con, one["queueId"]), "CANCELLED")
        report = pilot.history(20)
        self.assertEqual((report["compared"], report["exact"], report["verified"]), (1,0,0))
        self.assertEqual(report["items"][0]["outcome"], "CANCELLED")

    def test_evidence_only_first_failure_and_log_digest(self):
        log = self.root / "run.log"
        for message, category, started in [
                ("0xC0000008", "infrastructure", None),
                ("Missing Field Day baseline", "fixture", None),
                ("[INFO] 2 tests are now running at position 0\n - a:b: Missing stone on tick 22", "product", True),
                ("file.zip.lck (Access is denied)\n - a:b: no state on tick 12", "infrastructure", False),
                ("raw text with player_name and password", "unknown", None)]:
            with self.subTest(message=message):
                log.write_text(message)
                info = checks.diagnostic(log)
                self.assertEqual((info["category"], info["started"]), (category, started))
                self.assertEqual(info["logSha256"], hashlib.sha256(log.read_bytes()).hexdigest())
                self.assertNotIn("player_name", str(info))
                self.assertNotIn("password", str(info))

    def test_retry_links_original_and_retains_new_error(self):
        spec = self.spec
        row = dict(mod=spec["mod"], mods=[spec["mod"]], kind="providers", suite="storage",
                   target=pilot.FAST, status="FAIL", id="original", diagnostic={"signal":"first"})
        with patch.object(checks, "command", side_effect=OSError("Couldn't start")):
            result = checks.execute(row, {spec["mod"]:spec}, [], True)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["retryOf"], "original")
        self.assertTrue(result["diagnostic"]["logMissing"])
        self.assertEqual(row["diagnostic"]["signal"], "first")

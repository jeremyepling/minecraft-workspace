import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from tools.playtest import riverside_updates as u
from tools.playtest import riverside_receipts as r


class CollectionTest(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = 0
        self.enterContext(patch.object(u.time, "monotonic", side_effect=lambda: self.now))
        self.enterContext(patch.object(u.time, "time", side_effect=lambda: 100 + self.now))
        self.sleep = self.enterContext(patch.object(u.time, "sleep", side_effect=self.advance))
        self.rows = {m: {} for m in u.delivery.IDS}
        self.items = {m: dict(revision=str(i) * 40, version="1.2.3") for i, m in enumerate(self.rows)}
        self.states = {"hammer": "PASS"}
        self.enterContext(patch.object(r, "history", return_value={}))
        self.enterContext(patch.object(r, "latest", side_effect=self.latest))
        self.enterContext(patch.object(r, "finishing", side_effect=lambda j: j["state"] == "RUNNING"))
        self.enterContext(patch.object(r, "artifact", return_value=dict(job="verified", sha512="a"*128)))

    def advance(self, seconds):
        self.assertGreater(seconds, 0)
        self.now += seconds
        self.assertLessEqual(self.now, 90)

    def latest(self, data, mod, tip, approved=None):
        state = self.states.get(mod)
        return dict(state=state() if callable(state) else state) if state else None

    def collect(self, *mods, hints=()):
        return u.collect(self.state, self.rows, {m: self.items[m] for m in mods}, hints)[0]

    def test_immediate_lone_all_ready_and_inapplicable(self):
        self.assertEqual(list(self.collect("hammer")), ["hammer"])
        self.states.update(frenchies="FAIL", block_and_brush="QUEUED", brine="WAITING")
        self.assertEqual(list(self.collect(*self.items)), ["hammer"])
        self.states = dict.fromkeys(self.items, "PASS")
        self.assertEqual(set(self.collect(*self.items)), set(self.items))
        self.sleep.assert_not_called()

    def test_last_settlement_starts_immediately(self):
        for result in ("PASS", "FAIL", None, "CANCELLED", "SUPERSEDED"):
            with self.subTest(result=result):
                self.now = 0
                self.states["frenchies"] = lambda: "RUNNING" if self.now < 2 else result
                ready = self.collect("hammer", "frenchies")
                self.assertEqual("frenchies" in ready, result == "PASS")
                self.assertEqual(self.now, 2)

    def test_frozen_deadline_restart_and_fractional_remaining_time(self):
        self.states["frenchies"] = lambda: "RUNNING" if self.now < 89 else "PASS"
        self.states["brine"] = "RUNNING"
        ready = self.collect("hammer", "frenchies", "brine")
        self.assertEqual(set(ready), {"hammer", "frenchies"})
        self.assertEqual(self.now, 90)
        self.rows = u.read(self.state / "promotions.json")
        self.collect("hammer", "brine")
        self.assertEqual(self.now, 90)
        self.now = 89.75
        self.collect("hammer", "brine")
        self.sleep.assert_called_with(0.25)

    def test_publishing_only_with_live_witness_and_exact_remote(self):
        signal = self.state / "helper"
        signal.mkdir()
        (signal / "published").touch()
        self.states["frenchies"] = "PASS"
        item = self.items["frenchies"]
        hints = [("frenchies", item, signal)]
        with patch.object(u, "live_signal", return_value=True), patch.object(u, "git") as remote:
            remote.return_value = b"a"*40 + b"\trefs/heads/main"
            self.assertEqual(list(self.collect("hammer", hints=hints)), ["hammer"])
            remote.return_value = item["revision"].encode() + b"\trefs/heads/main"
            self.assertEqual(set(self.collect("hammer", hints=hints)), {"hammer", "frenchies"})
        self.sleep.assert_not_called()
        (signal / "published").unlink()
        with patch.object(u, "live_signal", side_effect=lambda *args: self.now < 3):
            self.assertEqual(list(self.collect("hammer", hints=hints)), ["hammer"])
        self.assertEqual(self.now, 3)

    def test_broken_member_excluded_before_dispatch(self):
        self.states["brine"] = "PASS"
        with patch.object(r, "artifact", side_effect=[{"sha512": "ok"}, ValueError("host changed")]):
            self.assertEqual(list(self.collect("hammer", "brine")), ["hammer"])
        self.sleep.assert_not_called()

    def test_slow_verification_cannot_extend_deadline(self):
        self.states["brine"] = "RUNNING"
        self.rows["hammer"]["readySince"] = 10.05
        entered, release = threading.Event(), threading.Event()
        def stuck(*args):
            entered.set()
            release.wait(timeout=2)
            return {"brine": {}}, {}, {}
        try:
            with patch.object(u, "observe_candidates", side_effect=stuck):
                self.assertEqual(list(self.collect("hammer", "brine")), ["hammer"])
                self.assertTrue(entered.is_set())
        finally:
            release.set()
        self.sleep.assert_not_called()


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        self.tip = "a"*40
        self.spec = dict(kind="parity", revision=self.tip, mod="builders-workshop",
                         modId="block_and_brush", dirty=None, scope="Iterate", branch="main",
                         checkout=str(r.wb.HOME.parent / "builders-workshop/main"), targets=[r.TARGET])
        self.run = dict(self.spec, id="attempt", queueId="target", outcome="PASS", local=False,
                        counts={r.TARGET: 4}, stamp="1", dirty=False)
        self.job = dict(kind="parity", id="target", mod="builders-workshop", spec=self.spec,
                        state="PASS", artifacts={r.TARGET: {"sha512": "1"*128}})
        self.data = dict(jobs=[self.run], queue=[self.job])

    def latest(self):
        return r.latest(self.data, "block_and_brush", self.tip)

    def test_target_full_and_direct_sealed(self):
        self.assertEqual(self.latest()["id"], "target")
        self.spec.update(scope="Full", targets=[r.TARGET, "26.3-fabric"])
        self.run.update(scope="Full", targets=self.spec["targets"])
        self.run["counts"]["26.3-fabric"] = 2
        self.job["artifacts"]["26.3-fabric"] = {}
        self.assertEqual(self.latest()["id"], "target")
        self.data["queue"] = []
        self.run.pop("queueId")
        self.assertIsNone(self.latest())
        self.data["directJars"] = {"attempt": self.job["artifacts"]}
        self.assertEqual(self.latest()["id"], "attempt")

    def test_pending_and_newer_failure_prevent_pass_reuse(self):
        for state in ("RUNNING", "FAIL", "SUPERSEDED"):
            recent = dict(self.job, state=state, id="retry", queued="2")
            self.data["queue"] = [recent, self.job]
            self.assertEqual(self.latest()["state"], state)

    def test_mismatches_rejected(self):
        for change in (dict(modId="hammer"), dict(checkout="other"), dict(scope="other"),
                       dict(branch="feature/test"), dict(dirty="dirty"), dict(revision="b"*40),
                       dict(mod="hammer"), dict(targets=["1.21.1-fabric"])):
            with self.subTest(change=change), patch.dict(self.spec, change):
                try:
                    job = self.latest()
                except ValueError:
                    continue
                self.assertTrue(job is None or job["state"] != "PASS")
        self.run["counts"][r.TARGET] = 0
        self.assertEqual(self.latest()["state"], "INVALID")

    def test_approved_retry_must_clear_latest_failure_with_the_same_artifact(self):
        item = self.job["artifacts"][r.TARGET]
        item["name"] = "block_and_brush-1.21.1-neoforge-0.0.94.jar"
        failed = dict(self.job, id="failed", state="FAIL", completed="2")
        retry = dict(self.job, id="retry", artifacts={r.TARGET: dict(item)})
        self.data["queue"] = [retry, failed, self.job]
        self.data["jobs"].insert(0, dict(self.run, id="retry-attempt", queueId="retry", stamp="3"))
        def approved():
            return r.latest(self.data, "block_and_brush", self.tip, "target")
        self.assertEqual(approved()["id"], "target")
        for change in (dict(sha512="2"*128), dict(name="other.jar")):
            with self.subTest(change=change), patch.dict(retry["artifacts"][r.TARGET], change):
                self.assertEqual(approved()["state"], "FAIL")
        with patch.dict(self.data["jobs"][0], counts={r.TARGET: 0}):
            self.assertEqual(approved()["state"], "INVALID")
        self.data["queue"].insert(0, dict(failed, id="later", completed="4"))
        self.assertEqual(approved()["id"], "later")

    def test_approved_job_survives_supersession_but_not_actual_failure_or_missing_proof(self):
        recent = dict(self.job, state="SUPERSEDED", id="retry", queued="2")
        self.data["queue"] = [recent, self.job]
        def approved():
            return r.latest(self.data, "block_and_brush", self.tip, "target")
        self.assertEqual(approved()["id"], "target")
        self.data["jobs"].insert(0, dict(self.run, queueId=None, id="direct", stamp="3"))
        self.assertEqual(approved()["id"], "target")
        self.data["queue"] = [recent]
        with self.assertRaisesRegex(ValueError, "Missing approved"):
            approved()
        recent["state"] = "FAIL"
        self.assertEqual(approved()["state"], "FAIL")

    def test_running_requires_a_live_workbench_lease(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lease = root / "worker.lock"
        job = dict(id="running", state="RUNNING")
        with patch.object(r.queue, "job_dir", return_value=root):
            self.assertFalse(r.finishing(job))
            with r.queue.exclusive(lease) as owned:
                self.assertTrue(owned)
                self.assertTrue(r.finishing(job))
            self.assertFalse(r.finishing(job))

    def test_scoped_missing_build_requires_exact_clean_main(self):
        with patch.object(r.queue, "request", return_value=self.spec) as request, patch.object(r.queue, "run") as run:
            r.prepare("block_and_brush", dict(revision="b"*40))
            run.assert_not_called()
            r.prepare("block_and_brush", dict(revision=self.tip))
            request.assert_called_with("builders-workshop", "main", "Iterate", True)
            run.assert_called_once_with(build=self.spec)

    def test_matching_client_still_requires_published_host(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        folder = root / "brine/local/pack-deploy" / self.tip
        (folder / "scripts").mkdir(parents=True)
        script = folder / "scripts/voice.js"
        script.write_bytes(b"published")
        record = dict(revision=self.tip, clients={"client": "hash"}, scripts={"voice.js": r.sync.digest(script)})
        (folder / "release.json").write_text(json.dumps(record))
        with patch.object(r.wb, "HOME", root / "workspace"), patch("versioning.bump_patch.HOST_FILES", ["voice.js"]), \
                patch.object(r.subprocess, "check_output", return_value=b"published"):
            r.companion(self.tip, "client", "hash")
            with self.assertRaises(ValueError):
                r.companion(self.tip, "client", "unknown")
            script.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                r.companion(self.tip, "client", "hash")

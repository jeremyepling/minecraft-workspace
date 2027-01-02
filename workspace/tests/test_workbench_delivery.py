"""Delivery only claims milestones backed by matching inputs."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_delivery as delivery


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.rev = "a" * 40
        self.jar = dict(sha256="b" * 64, sha512="c" * 128, version="1.2.3")
        self.projects = [dict(key="hammer", repository="jeremyepling/hammer", modId="hammer"),
                         dict(key="riverside", checkout="riverside")]
        self.run = dict(mod="hammer", branch="main", revision=self.rev, queueId="source",
                        targets=[delivery.builds.TARGET], dirty=False, scope="Full",
                        stamp="2027-01-01T00:00:02Z", outcome="PASS", local=False,
                        counts={delivery.builds.TARGET: 4})
        self.source = dict(id="source", kind="parity", spec=dict(self.run, modId="hammer"), mod="hammer",
                           artifacts={delivery.builds.TARGET: self.jar}, queued="2027-01-01T00:00:00Z",
                           completed="2027-01-01T00:00:45Z", state="PASS")
        self.pack = dict(version="0.7.22", revision="d" * 40, pins={"hammer": self.jar},
                         written=datetime(2027, 1, 1, 1, 0, tzinfo=timezone.utc),
                         sources={"hammer": dict(job="source", revision=self.rev)})

    def project(self, local=False, pending=None, extra=()):
        node = dict(mod="hammer", revision=self.rev, dirty=False,
                    promotion=dict(comparison=dict(main=dict(revision=self.rev), branches=[])))
        evidence = dict(jobs=[self.run], queue=[self.source], directJars={})
        receipts = list(delivery.builds.receipts(self.home, self.projects[0], evidence))
        with patch.dict(delivery.os.environ, LOCALAPPDATA=str(self.home)), \
                patch.object(delivery, "batch", side_effect=[self.pack, pending or {}]), \
                patch.object(delivery.builds, "receipts", return_value=receipts + list(extra)):
            delivery.enrich(self.home, self.projects, [node, dict(mod="riverside", revision="d"*40)],
                            {"hammer": self.jar}, evidence, local)
        return node["pipeline"]

    def test_exact_times_and_privacy(self):
        hosted = self.project()
        self.assertEqual(hosted["times"], dict(playable=45, full=45, installed=3600))
        self.assertNotRegex(json.dumps(hosted), r"source|2027-|[a-f]{40}")
        self.assertEqual(self.project(True)["jarHash"], self.jar["sha256"])
        self.pack["sources"]["hammer"]["job"] = "unrelated"
        self.assertNotIn("installed", self.project()["times"])
        self.pack["sources"].clear()
        self.assertNotIn("installed", self.project()["times"])

    def test_same_version_different_bytes_pending_and_moved_pack(self):
        pending = dict(self.pack, version="0.7.23", revision="f"*40,
                       pins={"hammer": dict(self.jar, sha256="e"*64)})
        row = self.project(pending=pending)
        self.assertEqual((row["approved"], row["lastInstall"]), ("0.7.23", "0.7.22"))
        self.assertTrue(row["pending"] and row["superseded"])
        self.assertEqual(row["pinState"], "different")
        self.jar = dict(self.jar, sha512="e"*128)
        self.assertNotIn("installed", self.project()["times"])

    def test_ambiguous_superseded_and_wrong_revision(self):
        row = self.project(extra=[(self.run, "e"*128, "Parity")])
        self.assertTrue(row["ambiguous"])
        self.assertNotIn("times", row)
        self.source["state"] = "SUPERSEDED"
        self.assertNotIn("times", self.project())
        self.source["state"] = "PASS"
        self.run["revision"] = "e"*40
        self.assertNotIn("times", self.project())

    def test_manifest_and_job_binding(self):
        entries = [dict(name=f"{key}-1.21.1-neoforge-1.2.3.jar", sha256="b"*64, local=True)
                   for key in delivery.pack.IDS]
        raw = json.dumps(dict(name=delivery.pack.NAME, game="1.21.1", loader="neoforge-21.1.268", mods=entries))
        row = dict(self.pack, changes={"hammer": dict(new=delivery.pack.pins(json.loads(raw))["hammer"])}, job="job")
        del row["written"]
        (self.home / "installed.json").write_text(json.dumps(row))
        job = dict(mod="riverside", kind="project", state="PASS", completed="2025-01-01T00:00:00Z",
                   projectChecks=["pack"], spec=dict(scope="Full", dirty=False, revision=row["revision"],
                   targets=["pack"], pack=dict(manifestSha256=hashlib.sha256(raw.encode()).hexdigest())))
        def read():
            with patch.object(delivery.builds, "git", side_effect=[raw, 'VERSION = "0.7.22"']):
                return delivery.batch(self.home, "installed", self.home, {"job": job})
        self.assertEqual(read()["version"], "0.7.22")
        job["spec"]["pack"]["manifestSha256"] = "a"*64
        self.assertFalse(read())

    def test_nightly_reuse_failures_and_unmatched_partners(self):
        revisions = dict(hammer=self.rev, frenchies="b"*40)
        row = dict(mod="hammer", status="PASS", verified=True, reused=True, revision="f"*40,
                   requestedRevision=self.rev, reason="private")
        case = dict(revisions=dict(revisions), mods=list(revisions), status="UNAVAILABLE")
        report = dict(finished="2027-01-01T00:00:00Z", preview=False, standalone=dict(items=[row]),
                      integrations=dict(items=[case]), riverside=dict(status="BLOCKED"))
        def health():
            return delivery.nightly(report, revisions, "hammer")
        self.assertEqual(health()["state"], "review")
        self.assertNotIn("private", json.dumps(health()))
        case["status"] = "PASS"
        self.assertEqual(health()["state"], "pass")
        case["status"] = "FAIL"
        self.assertEqual(health()["state"], "blocked")
        revisions["frenchies"] = "d"*40
        self.assertEqual(health()["state"], "superseded")
        self.assertEqual(delivery.nightly(report, revisions, "riverside")["state"], "blocked")
        self.assertEqual(delivery.nightly(report, revisions, "brine")["state"], "outside")
        report["preview"] = True
        self.assertFalse(health())

    def test_only_published_releases(self):
        repo = self.projects[0]["repository"]
        record = dict(tagName="v1.2.3", isDraft=True, isPrerelease=False,
                      tagCommit=dict(oid=self.rev), publishedAt="2027-01-01T00:00:00Z")
        def observe():
            (self.home / "official-releases.json").write_text(json.dumps(
                dict(at="2027-01-02T00:00:00Z", releases={repo: record})))
            return delivery.publication(self.home, repo)
        self.assertFalse(observe())
        record["isDraft"] = False
        self.assertEqual(observe()["revision"], self.rev)
        record["tagName"] = "private"
        self.assertFalse(observe())

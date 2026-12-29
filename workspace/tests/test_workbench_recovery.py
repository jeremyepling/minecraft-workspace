"""Read-only restoration checks using a disposable Workbench archive."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_queue as queue
import workbench_recovery as recovery
from workbench_evidence import digest


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(wb, DATA=data, DB=data / "history.sqlite3"))
        folder = data / "integrations/attempt"
        (folder / "logs").mkdir(parents=True)
        self.phase = folder / "logs/phase.log"
        self.phase.write_bytes(b"phase output")
        self.manifest = folder / "archived.json"
        self.manifest.write_text(json.dumps(dict(scenarios={"combined": dict(logs=[str(self.phase)])},
                                               logSha256={str(self.phase): digest(self.phase)})))
        self.target = "26.3-fabric"
        self.stamp = "2026-12-28T08:00:00+00:00"
        self.receipt = dict(status="PASS", target=self.target, kind="combined", evidence=str(self.manifest),
                            sha256=digest(self.manifest), revisions={"hammer": "a", "frenchies": "b"})
        (data / "artifacts").mkdir()
        temp = data / "output.jar"
        temp.write_bytes(b"jar contents")
        checksum = digest(temp, "sha512")
        self.jar = temp.rename(queue.artifact_path(checksum))
        with wb.database() as con:
            wb.append(con, "integration", self.stamp, self.receipt)
            wb.append(con, "integration", self.stamp, dict(self.receipt, status="FAIL", evidence="missing"))
            key = queue.insert(con, dict(mod="hammer", kind="parity", targets=[self.target]))
            queue.save(con, queue.lookup(con, key), "PASS", completed=self.stamp,
                       artifacts={self.target: dict(sha512=checksum)})

    def test_read_only_and_scope(self):
        original = wb.DB.read_bytes()
        result = recovery.audit(since="2026-12-28T03:00:00-05:00")
        self.assertTrue(result["verified"])
        self.assertEqual((result["verifiedIntegrations"], result["verifiedJobs"]), (1, 1))
        self.assertEqual(result["files"]["phaseLogs"]["verified"], 1)
        self.assertEqual(recovery.audit(mod="frenchies")["parityJobs"], 0)
        self.assertTrue(recovery.audit(mod="frenchies")["verified"])
        self.assertFalse(recovery.audit(until=self.stamp)["verified"])
        with self.assertRaises(ValueError):
            recovery.audit(since="2026-12-28")
        self.assertEqual(wb.DB.read_bytes(), original)

    def test_missing_changed_and_restored(self):
        self.phase.unlink()
        self.jar.write_bytes(b"wrong jar")
        result = recovery.audit()
        self.assertFalse(result["verified"])
        self.assertEqual(result["problems"], {"missing": 1, "changed": 1})
        self.assertEqual((result["verifiedIntegrations"], result["verifiedJobs"]), (0, 0))
        self.assertFalse(self.phase.exists())
        self.phase.write_bytes(b"wrong phase")
        self.jar.unlink()
        issues = {r["kind"]:r["status"] for r in recovery.audit()["issues"]}
        self.assertEqual(issues, {"phaseLogs":"changed", "jars":"missing"})
        self.jar.write_bytes(b"jar contents")
        self.phase.write_bytes(b"phase output")
        self.assertTrue(recovery.audit()["verified"])

    def test_unhashed_legacy_logs_and_external_paths_never_pass(self):
        old = self.manifest.with_name("original.json")
        old.write_text(json.dumps(dict(scenarios={"old":dict(logs=[str(self.phase)])})))
        outside = wb.DATA / "elsewhere.log"
        outside.write_bytes(b"unrelated")
        other = self.manifest.with_name("outside.json")
        other.write_text(json.dumps(dict(scenarios={"bad":dict(logs=[str(outside)])},
                                         logSha256={str(outside):digest(outside)})))
        with wb.database() as con:
            for p in (old, other):
                wb.append(con, "integration", self.stamp, dict(self.receipt, evidence=str(p), sha256=digest(p)))
        result = recovery.audit()
        self.assertFalse(result["verified"])
        self.assertEqual(result["verifiedIntegrations"], 1)
        self.assertEqual(result["problems"], {"unhashedPhaseLogs":1, "outsideArchive":1})

    def test_invalid_or_tampered_manifest_cannot_vouch_for_logs(self):
        self.manifest.write_text("{}")
        result = recovery.audit()
        self.assertFalse(result["verified"])
        self.assertEqual(result["problems"], {"changed":1})
        self.assertEqual(result["files"]["phaseLogs"]["checked"], 0)
        with wb.database() as con:
            wb.append(con, "integration", self.stamp, dict(self.receipt, sha256=digest(self.manifest)))
        self.assertEqual(recovery.audit()["problems"]["invalidManifest"], 1)
        self.manifest.unlink()
        self.assertEqual(recovery.audit()["problems"], {"missing": 2})

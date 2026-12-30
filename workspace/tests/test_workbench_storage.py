import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_storage as storage


class StorageComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.first = self.receipt("first")

    def receipt(self, name, build="a", runtime="b", test="storage", provider="1.0", pin="example:storage:1"):
        path = self.root / name
        target = "26.4.1-neoforge"
        result = dict(status="passed", target=target, providers={"storage": provider},
                      tests=[test], absentTests=["empty"], order=["absent", "present"],
                      builds=dict(absent=build * 64, present=build * 64))
        if runtime:
            result["storageEnvironment"] = runtime * 64
        path.write_text(json.dumps(result))
        return dict(status="PASS", target=target, kind="providers", pins={"storage": [pin]},
                    providers=result["providers"], required=[test], standaloneTests=["empty"],
                    hidden=[], tests=[test], absentTests=["empty"], buildSha256=build * 64,
                    evidence=str(path), sha256=storage.checks.digest(path))

    def compare(self, other, paths=None):
        return storage.comparison(self.first, other, paths or [storage.PALETTE], ["a"*128]*2)["status"]

    def test_only_isolated_fixture_change_is_a_candidate(self):
        other = self.receipt("after")
        self.assertEqual(self.compare(other), "candidate")
        self.assertEqual(self.compare(other, [storage.MALLET]), "candidate")
        self.assertEqual(self.compare(other, [storage.MALLET, storage.PALETTE]), "different")
        for jars, expected in [([None, "a"*128], "unknown"), (["a"*128, "b"*128], "different")]:
            self.assertEqual(storage.comparison(self.first, other, [storage.MALLET], jars)["status"], expected)
        for path in ("scripts/provider_matrix.py", "src/gametest/Assertion.java", "gradle.properties"):
            self.assertEqual(self.compare(other, [storage.PALETTE, path]), "different")
        for change in (dict(build="c"), dict(test="other"), dict(provider="2"), dict(pin="other"), dict(runtime="f")):
            self.assertEqual(self.compare(self.receipt("after", **change)), "different")

    def test_never_infer_missing_or_damaged_evidence(self):
        self.assertEqual(self.compare(None), "unknown")
        self.assertEqual(self.compare(self.receipt("old", runtime=None)), "unknown")
        other = self.receipt("after")
        self.assertEqual(self.compare(dict(other, status="RUNNING")), "unknown")
        self.assertEqual(self.compare(dict(other, tests=["fake"])), "unknown")
        Path(other["evidence"]).write_text("{}")
        self.assertEqual(self.compare(other), "unknown")

    def test_pinned_harness_and_loader_blobs_use_the_reviewed_revision(self):
        raw = b"100644 blob abc\tscripts/provider_matrix.py\000100644 blob def\tgradle/fabric.gradle\0"
        with patch.object(storage.subprocess, "check_output", return_value=raw) as git:
            hashes = storage.input_hashes(self.root, "a"*40, ["26.3-fabric", "26.3-neoforge"])
        self.assertIn("a"*40, git.call_args.args[0])
        self.assertEqual(hashes["26.3-fabric"]["fabricLoader"], "def")
        self.assertNotIn("fabricLoader", hashes["26.3-neoforge"])
        self.assertEqual(hashes["26.3-neoforge"]["harness"], "abc")
        self.assertIsNone(hashes["26.3-neoforge"]["providers"])

    def test_stamp_reports_changed_components_without_exposing_options(self):
        path = Path(self.first["evidence"])
        original = {"runtime": "a" * 64, "jdk21/java": "b" * 64, "assertions": "c" * 64}
        for key in original:
            with self.subTest(key=key), patch.object(storage, "components", return_value={**original, key: "f" * 64}):
                with self.assertRaisesRegex(ValueError, "Storage inputs changed: " + key):
                    storage.stamp(self.first["target"], json.dumps(original), path)
        with patch.object(storage, "components", return_value=original):
            storage.stamp(self.first["target"], json.dumps(original), path)
        self.assertEqual(json.loads(path.read_text())["storageEnvironment"], storage.fingerprint(original))

    def test_stamp_requires_same_runner_before_and_after(self):
        path = Path(self.first["evidence"])
        with patch.object(storage, "environment", return_value="d" * 64):
            with self.assertRaises(ValueError):
                storage.stamp(self.first["target"], "e" * 64, path)
            storage.stamp(self.first["target"], "d" * 64, path)
        self.assertEqual(json.loads(path.read_text())["storageEnvironment"], "d" * 64)

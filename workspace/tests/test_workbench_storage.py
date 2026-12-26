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
        return storage.comparison(self.first, other, paths or [storage.PALETTE])["status"]

    def test_only_isolated_palette_change_is_a_candidate(self):
        other = self.receipt("after")
        self.assertEqual(self.compare(other), "candidate")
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

    def test_stamp_requires_same_runner_before_and_after(self):
        path = Path(self.first["evidence"])
        with patch.object(storage, "environment", return_value="d" * 64):
            with self.assertRaises(ValueError):
                storage.stamp(self.first["target"], "e" * 64, path)
            storage.stamp(self.first["target"], "d" * 64, path)
        self.assertEqual(json.loads(path.read_text())["storageEnvironment"], "d" * 64)

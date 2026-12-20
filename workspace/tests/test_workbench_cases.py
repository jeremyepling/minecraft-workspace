import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_explore as lab
import workbench_cases as cases


class RegressionCases(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(patch.multiple(wb, DATA=self.root, DB=self.root / "history.sqlite3"))
        self.enterContext(patch.object(sys, "stdout", io.StringIO()))
        self.enterContext(patch.object(sys, "stderr", io.StringIO()))
        (self.root / "Install-MinecraftWorkspace.ps1").touch()
        path = self.root / "workspace/tools/sequences/regressions.json"
        path.parent.mkdir(parents=True)
        path.write_text("[]")
        self.enterContext(patch.object(cases, "FILE", path))
        self.sources = {"BrushSequence.java": b"fixture", "BrushRequests.java": b"logic",
                        "PreviewRequests.java": b"preview"}
        hashes = {k: hashlib.sha256(v).hexdigest() for k, v in self.sources.items()}
        self.actions = ["USE", "ACCEPT", "ESCAPE", "USE"]
        self.failure = dict(mod=lab.MOD, scenario="brush", outcome="FAIL:blocked-reselection",
                            revision=lab.OLD_BRUSH, sourceSha256=hashes, dirty=None, historical=True,
                            actions=["RESET", *self.actions], reduced=self.actions, reductionComplete=True,
                            seed=42, java="JDK")
        self.replay = dict(self.failure, replayOf="original", actions=self.actions, control=False)
        self.control = dict(self.replay, outcome="PASS", revision="a"*40, historical=False, control=True,
                            sourceSha256=dict(hashes, **{"BrushRequests.java": "b"*64}))

    def test_discover_only_unregistered_confirmed_cases(self):
        rows = [dict(self.failure, id="original"), dict(self.replay, id="r"), dict(self.control, id="c")]
        self.assertFalse(list(cases.candidates(rows[:2])))
        self.assertEqual([r["control"] for r in cases.candidates(rows)], ["c"])
        cases.promote(self.root, cases.confirmed("original", *rows))
        self.assertFalse(list(cases.candidates(rows)))

    def test_reject_unconfirmed_or_unrelated_evidence(self):
        for index, change in [(0, dict(reductionComplete=False)), (0, dict(outcome="UNSTABLE")),
                              (1, dict(replayOf="other")), (1, dict(outcome="FAIL:different")),
                              (1, dict(dirty="dirty")), (2, dict(actions=self.failure["actions"])),
                              (2, dict(sourceSha256=self.failure["sourceSha256"])),
                              (2, dict(outcome="INVALID")), (2, dict(control=False)),
                              (2, dict(sourceSha256=dict(self.control["sourceSha256"],
                                                         **{"BrushSequence.java": "c"*64})))]:
            rows = [self.failure, self.replay, self.control]
            rows[index] = dict(rows[index], **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                cases.confirmed("original", *rows)

    def test_promotion_and_automatic_execution(self):
        with wb.database() as con:
            for key, record in zip(("original", "bad", "fixed"), (self.failure, self.replay, self.control)):
                wb.append(con, "exploration", wb.now(), record, key)
        args = ["promote", "original", "--replay", "bad", "--control", "fixed", "--checkout", str(self.root)]
        self.assertEqual(lab.main(args), 0)
        self.assertEqual(lab.main(args), 0)
        case, = cases.selected("brush")
        self.assertEqual(case["actions"], self.actions)
        self.assertIsNone(lab.corpus_hash("hammer"))
        spec = dict(revision="a"*40, dirty=None)
        self.enterContext(patch.object(lab.queue, "build_spec", return_value=spec))
        self.enterContext(patch.object(lab, "inputs", return_value=self.sources))
        self.enterContext(patch.object(lab.subprocess, "check_output", return_value="Java 25"))
        seen = []
        def run(batch):
            seen.extend(batch)
            return ["PASS"]
        self.enterContext(patch.object(lab, "compile_brush", return_value=run))
        self.assertEqual(lab.main(["brush", "--runs", "16"]), 0)
        self.assertEqual(seen[0], self.actions)
        with wb.database(readonly=True) as con:
            receipt, = wb.rows(con, "sequence-case")
            self.assertEqual(receipt["corpusHash"], lab.corpus_hash("brush"))
            self.assertEqual(len(list(wb.rows(con, "exploration"))), 19)
        with patch.object(lab, "compile_brush", return_value=lambda batch: ["FAIL:unexpected"]), \
                patch.object(lab, "brush_actions", side_effect=AssertionError):
            self.assertEqual(lab.main(["brush"]), 1)
        self.sources["BrushSequence.java"] = b"changed"
        with self.assertRaises(SystemExit):
            lab.main(["brush"])

    def test_vocabulary_limits_and_duplicate_rejection(self):
        case = cases.confirmed("original", self.failure, self.replay, self.control)
        for scenario, adapter in cases.ADAPTERS.items():
            cases.validate_actions(scenario, adapter.generate(12, 32))
        for invalid in ([], ["USE\nRESET"], ["USE"]*257, "USE", [42]):
            with self.assertRaises(ValueError):
                cases.validate(dict(case, actions=invalid))
        cases.FILE.write_text(json.dumps([case, case]))
        with self.assertRaises(ValueError):
            lab.corpus_hash("brush")

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_explore as lab
import workbench_mcp as mcp
import workbench_multiplayer as multiplayer


class ActionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.enterContext(patch.multiple(wb, HOME=self.root, DATA=self.root, DB=self.root / "db"))

    def test_generator_vocabulary_and_reproducibility(self):
        for adapter in lab.ADAPTERS.values():
            for seed in range(40):
                with self.subTest(case=adapter.MAIN, seed=seed):
                    sequence = adapter.generate(seed, 256)
                    self.assertEqual(len(sequence), 256)
                    self.assertEqual(sequence, adapter.generate(seed, 256))
                    self.assertTrue(set(sequence) <= adapter.ACTIONS)
                    self.assertEqual(sequence[:8], adapter.generate(seed, 8))

    def test_replay_uses_saved_actions_and_pinned_assertions(self):
        spec = dict(checkout=str(self.root), dirty=None, revision="a"*40)
        self.enterContext(patch.object(lab.queue, "build_spec", return_value=spec))
        self.enterContext(patch.object(lab.queue, "assert_pinned"))
        self.enterContext(patch.object(lab.subprocess, "check_output", return_value="Java 25"))
        self.enterContext(patch.object(lab, "compile_batch", return_value=lambda batch: ["PASS"] * len(batch)))

        def invoke(*args):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(lab.main(list(args)), 0)
            return json.loads(out.getvalue())

        for name, adapter in lab.ADAPTERS.items():
            for filename in adapter.SOURCES:
                source = self.root / filename
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text("original")
            initial = invoke(name, "--steps", "64")
            self.assertEqual(initial["mod"], name)
            self.assertEqual(initial["fixtureRevision"], initial["sourceSha256"][initial["fixture"]])
            with patch.object(adapter, "generate", side_effect=AssertionError("must not regenerate")):
                replay = invoke("replay", initial["id"])
            self.assertEqual(initial["actions"], replay["actions"])
            source.write_text("changed")
            with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                invoke("replay", initial["id"])
            self.assertTrue(invoke("replay", initial["id"], "--control")["sameOutcome"])
            with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                invoke(name, "--historical")

    def test_exact_case_and_runtime_required(self):
        report, log = self.root / "report.xml", self.root / "latest.log"
        for mod, (selector, _) in multiplayer.CASES.items():
            mid = selector.split(":")[0]
            fabric = ("Loading Minecraft 26.3 with Fabric Loader 0.19.5\n"
                      "\t- minecraft 26.3\n\t- fabric-api 1\n\t- fabricloader 0.19.5\n"
                      f"\t- {mid} 0.0.7\n")
            neo = ("\t\tBlock & Brush 0.0.7 (block_and_brush)\n"
                   "\t\tMinecraft 26.3 (minecraft)\n\t\tNeoForge 26.3.0.101 (neoforge)\n")
            header = neo if mod == "builders-workshop" else fabric
            complete = header + "All 1 required tests passed :)\n"
            test = f'<testcase name="{selector}"></testcase>'
            report.write_text("<testsuite>" + test + "</testsuite>")
            log.write_text(complete)
            self.assertEqual(multiplayer.verify(report, log, selector, "0.0.7")[mid], "0.0.7")
            for bad in (header, complete.replace("0.0.7","0.0.8"), complete.replace("26.3","26.4")):
                log.write_text(bad)
                with self.assertRaises(ValueError):
                    multiplayer.verify(report, log, selector, "0.0.7")
            log.write_text(complete)
            for case in (test + test, test.replace(selector,"other"), *(
                    test.replace("</testcase>",f"<{tag}/></testcase>") for tag in ("failure","error","skipped"))):
                report.write_text("<testsuite>" + case + "</testsuite>")
                with self.assertRaises(ValueError):
                    multiplayer.verify(report, log, selector, "0.0.7")

    def test_unchanged_xml_cannot_be_reused_and_failed_attempt_is_preserved(self):
        spec = dict(checkout=str(self.root), dirty=None, revision="a", targets=["26.3-fabric"])
        self.enterContext(patch.object(multiplayer.queue, "build_spec", return_value=spec))
        self.enterContext(patch.object(Path, "cwd", return_value=self.root))
        (self.root / "gradle.properties").write_text("mod_version=0.0.5")
        server = self.root / "versions/26.3-fabric/run/gameTestServer"
        (server / "logs").mkdir(parents=True)
        (server / "gametest.xml").write_text('<testcase name="hammer:hammer_single_is_per_tool"/>')
        with patch.object(multiplayer.subprocess, "run", return_value=subprocess.CompletedProcess([],0)):
            with self.assertRaises(FileNotFoundError):
                multiplayer.run("hammer", True)
        history = mcp.call("minecraft_history", dict(kind="multiplayer", mod="hammer"))["items"]
        self.assertEqual(history[0]["failure"], "report verification")
        self.assertEqual(history[0]["outcome"], "FAIL")
        self.assertEqual(mcp.call("minecraft_triage", {"mod":"hammer"})["items"][0]["id"], history[0]["id"])
        row, = wb.coverage({"hammer":dict(kind="mod",targets=spec["targets"])}, {"hammer":"a"},
                           [], [], [], [], [], history)
        self.assertFalse(row["multiplayer"])
        self.assertEqual(row["twoPlayerGameTest"], "FAIL")
        self.assertEqual(row["restartStatus"], "UNTESTED")

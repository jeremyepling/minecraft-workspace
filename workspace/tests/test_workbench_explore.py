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


class ExploreTest(unittest.TestCase):
    def test_seeded_actions_follow_preconditions(self):
        self.assertEqual(lab.brush_actions(42, 64), lab.brush_actions(42, 64))
        self.assertNotEqual(lab.brush_actions(42, 64), lab.brush_actions(43, 64))
        for seed in range(100):
            waiting = selected = False
            closes = 0
            for action in lab.brush_actions(seed, 256):
                if action == "USE":
                    self.assertFalse(waiting or selected)
                    waiting = True
                elif action == "ESCAPE":
                    self.assertTrue(selected)
                    selected = False
                    closes += 1
                elif action == "ACK":
                    self.assertGreater(closes, 0)
                    closes -= 1
                elif action == "RESET":
                    waiting = selected = False
                    closes = 0
                else:
                    self.assertTrue(waiting)
                    self.assertIn(action, ("ACCEPT", "DENY"))
                    selected = action == "ACCEPT"
                    waiting = False

    def test_minimization_keeps_the_original_failure(self):
        def oracle(seq):
            if "START" not in seq:
                return "INVALID"
            if "INTERRUPT" not in seq:
                return "FAIL:different"
            return "FAIL:original" if seq.index("START") < seq.index("INTERRUPT") else "PASS"
        actions = ["WAIT"]*20 + ["START", "WAIT", "INTERRUPT", "WAIT"]
        run = lambda batch: [oracle(s) for s in batch]
        result = lab.explore(run, actions)
        self.assertEqual(result["actions"], actions)
        self.assertEqual(result["reduced"], ["START", "INTERRUPT"])
        self.assertTrue(result["reductionComplete"])
        self.assertEqual(result["outcome"], "FAIL:original")
        self.assertEqual(lab.minimize(run, actions, "FAIL:original", 1), (actions, 0, False))

    def test_unstable_original_or_reduction_is_inconclusive(self):
        for observations in (["FAIL:original", "PASS"],
                             ["FAIL:original", "FAIL:original", "PASS", "FAIL:original"]):
            answers = iter(observations)
            result = lab.explore(lambda batch: [next(answers)], ["USE"])
            self.assertEqual(result["outcome"], "UNSTABLE")
            self.assertEqual(result["observations"], observations)

    def test_bad_fixture_and_runner_errors_do_not_count_as_gameplay(self):
        for output in ([], ["PASS", "PASS"], ["INVALID"], ["FAIL"], ["FAIL:bad message"]):
            with self.assertRaises(ValueError):
                lab.explore(lambda batch: output, ["USE"])
        with self.assertRaises(subprocess.TimeoutExpired):
            lab.explore(lambda batch: (_ for _ in ()).throw(subprocess.TimeoutExpired("java", 10)), ["USE"])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Escape"):
                lab.compile_brush(Path(tmp), {"BrushSequence.java": b"changed"}, True)

    def test_history_replay_and_separate_control(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        self.enterContext(patch.multiple(wb, DATA=data, DB=data / "history.sqlite3"))
        self.enterContext(patch.object(lab.cases, "selected", return_value=[]))
        spec = dict(revision="a"*40, dirty=None)
        build = self.enterContext(patch.object(lab.queue, "build_spec", return_value=spec))
        sources = {"BrushSequence.java": b"fixture", "BrushRequests.java": b"logic"}
        self.enterContext(patch.object(lab, "inputs", return_value=sources))
        self.enterContext(patch.object(lab.subprocess, "check_output", return_value="Java 25"))
        def compile_fake(folder, inputs, historical):
            def run(batch):
                return ["FAIL:old" if historical and "ESCAPE" in seq else "PASS" for seq in batch]
            return run
        self.enterContext(patch.object(lab, "compile_brush", side_effect=compile_fake))
        def invoke(code, *args):
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(lab.main(list(args)), code)
            return list(map(json.loads, stream.getvalue().splitlines()))

        for option, value in [("--steps","0"), ("--steps","257"), ("--runs","33"), ("--seed","-1")]:
            with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                lab.main(["brush", option, value])
        build.assert_not_called()
        saved, = invoke(1, "brush", "--historical", "--runs", "4")
        key = saved["id"]
        self.assertEqual(saved["revision"], lab.OLD_BRUSH)
        self.assertEqual(saved["reduced"], ["ESCAPE"])
        replay, = invoke(1, "replay", key)
        self.assertEqual(replay["actions"], ["ESCAPE"])
        full, = invoke(1, "replay", key, "--full")
        self.assertEqual(full["actions"], saved["actions"])
        sources["BrushRequests.java"] = b"new logic"
        with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
            lab.main(["replay", key])
        control, = invoke(0, "replay", key, "--control")
        self.assertFalse(control["sameOutcome"])
        self.assertEqual(control["replayOf"], key)
        self.assertEqual(control["revision"], "a"*40)
        sources["BrushSequence.java"] = b"changed assertions"
        with patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
            lab.main(["replay", key, "--control"])
        self.assertEqual([r["seed"] for r in invoke(0, "brush", "--runs", "2", "--seed", "7")], [7, 8])
        history = mcp.call("minecraft_history", dict(kind="explorations", mod=lab.MOD))
        self.assertEqual(history["total"], 6)
        self.assertEqual(history["items"][-1]["outcome"], "FAIL:old")
        with self.assertRaises(ValueError):
            lab.previous("../../missing")
        with self.assertRaises(ValueError):
            mcp.call("minecraft_history", dict(kind="explorations", command="replay"))


if __name__ == "__main__":
    unittest.main()

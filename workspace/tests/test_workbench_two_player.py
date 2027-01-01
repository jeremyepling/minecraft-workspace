import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_persistence as runner
from playtest import two_player as probe


class TwoPlayerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.token = "a" * 32
        self.case = probe.CASES["hammer"]

    def launch(self, server, java, recipe, setup, verify):
        self.assertEqual(recipe["functions"], [])
        self.assertEqual(recipe["checks"], {})
        run, phase, a, b = (server / "probe.txt").read_text().splitlines()
        self.assertNotEqual(a, b)
        order = [a, b] if phase == "1" else [b, a]
        line = " ".join(["PASS", run, phase, self.case["entry"], *order])
        result = server / f"phase-{phase}.result"
        result.write_text(self.change(line))
        (server / "logs").mkdir(exist_ok=True)
        (server / "logs/latest.log").write_text(" - fabricloader 1\n - workbench_probe 1.0.0\n")
        setup(self.fail, self.fail, recipe)  # No commands should supply either inventory.

    @staticmethod
    def change(line):
        return line

    def test_every_adapter_requires_reversed_live_profiles_for_the_same_run(self):
        self.assertEqual(set(probe.CASES), set(runner.MODS))
        for mod, case in probe.CASES.items():
            self.case = case
            server = self.home / mod
            server.mkdir()
            with patch.object(probe.world_recipe, "run_server", self.launch):
                first, second = [probe.exercise(server, {}, case, n, self.token, {}) for n in (1, 2)]
                self.assertEqual(first["joinOrder"], second["joinOrder"][::-1])
                self.assertNotEqual(first["result"], second["result"])
                with self.assertRaisesRegex(ValueError, "Stale"):
                    probe.exercise(server, {}, case, 2, self.token, {})

    def test_mismatched_phase_token_adapter_or_duplicate_player_is_not_a_pass(self):
        for i, change in enumerate([
            lambda s: s.replace(" 2 ", " 1 "),
            lambda s: s.replace(self.token, "b" * 32),
            lambda s: s.replace("workbench.Hammer", "workbench.Flora"),
            lambda s: s.replace(s.split()[-1], s.split()[-2]),
            lambda s: "FAIL inventory slot 0",
        ]):
            server = self.home / str(i)
            server.mkdir()
            self.change = change
            with patch.object(probe.world_recipe, "run_server", self.launch), self.assertRaises(ValueError):
                probe.exercise(server, {}, self.case, 2, self.token, {})

    def test_one_private_copy_and_two_players_in_receipt(self):
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        spec = dict(kind="parity", mod="hammer", modId="hammer", branch="main", dirty=None, revision="abc")
        jar = dict(name="hammer-26.3-fabric-0.0.5.jar", sha512="a" * 128)
        job = dict(state="PASS", spec=spec, artifacts={runner.TARGET: jar})
        with wb.database() as con:
            con.execute("INSERT INTO queue VALUES (?, ?, ?)", (self.token, "PASS", json.dumps(job)))
        archive = self.home / "base.zip"
        archive.write_bytes(b"baseline")

        def copy(_, world, *args):
            world.mkdir()
            recipe = dict(name=world.name, id="field-day", seed=7723119, loaderVersion="1",
                          jarSha512={}, stations=["hammer"], mods=["fabric-api", "hammer"])
            (world / "world-recipe.json").write_text(json.dumps(recipe))
            (world / "level.dat").write_bytes(b"data")

        def build(server, mod):
            self.assertTrue((server / "Hammer Proving Grounds/level.dat").exists())
            (server / "mods").mkdir()
            (server / "mods/workbench_probe.jar").write_bytes(b"test only")
            return "fixture"

        with patch.object(runner, "prepare", return_value=dict(fabricloader="1")), \
             patch.object(runner, "baseline", return_value=archive), \
             patch.object(runner.world_recipe, "copy_world", side_effect=copy) as copies, \
             patch.object(probe, "build", side_effect=build) as builds, \
             patch.object(probe.world_recipe, "run_server", side_effect=self.launch) as servers:
            result = runner.run(self.token, two_players=True)
            self.assertEqual(result["scenario"], "field-day-two-player")
            self.assertEqual(result["players"], 2)
            self.assertEqual(result["loaded"]["workbench_probe"], probe.VERSION)
            self.assertIn("workbench_probe.jar", result["jars"])
            self.assertEqual(result["outcome"], "PASS")
            self.assertEqual([p["phase"] for p in result["phases"]], [1, 2])
            copies.assert_called_once()
            builds.assert_called_once()
            first, second = servers.call_args_list
            self.assertEqual(first.args[0], second.args[0])

            self.change = lambda line: "FAIL recovery" if " 2 " in line else line
            with patch.object(runner, "record") as record, self.assertRaises(ValueError):
                runner.run(self.token, two_players=True)
            failure = record.call_args.args[1]
            self.assertEqual((failure["outcome"], failure["failurePhase"]), ("FAIL", 2))
            self.assertEqual(len(failure["phases"]), 1)
            self.assertEqual(failure["players"], 2)
            self.assertIn("recovery", failure["failure"])

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_analysis as analysis
import workbench_evidence as evidence
import workbench_persistence as station


class PersistenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        self.spec = dict(kind="parity", mod="hammer", modId="hammer", branch="main", dirty=None, revision="a")
        self.jar = dict(name="hammer-26.3-fabric-0.0.5.jar", sha512="a"*128)
        self.job = dict(state="PASS", spec=self.spec, artifacts={station.TARGET: self.jar})

    def test_wrong_job_target_and_mod_are_rejected(self):
        self.assertEqual(station.pinned(self.job), (self.spec, self.jar))
        for change in (dict(state="FAIL"), dict(artifacts={}),
                       dict(spec=dict(self.spec, dirty="edited")),
                       dict(spec=dict(self.spec, modId="florafauna")),
                       dict(artifacts={station.TARGET: dict(self.jar, name="../hammer.jar")})):
            with self.assertRaises(ValueError):
                station.pinned(dict(self.job, **change))

    def test_runtime_requires_exact_loaded_mod_set(self):
        log = "\t- hammer 0.0.5\n\t- fabric-api 1\n\t   |-- nested 2\n"
        expected = {"hammer":"0.0.5", "fabric-api":"1"}
        station.runtime_check(log, expected)
        for wrong in (log * 2, log + "\t- frenchies 1\n", log.replace("0.0.5","0.0.4"), ""):
            with self.assertRaises(ValueError):
                station.runtime_check(wrong, expected)

    def test_clean_copy_is_seeded_once_and_reopen_only_observes(self):
        token = "a"*32
        for mod in station.MODS:
            fixture = station.persistence_cases.case(mod, token)
            sends, probes = [], []
            def launch(server, java, recipe, setup, verify):
                self.assertEqual(recipe["functions"], [])
                self.assertEqual(recipe["checks"], {})
                sends.append([])
                probes.append([])
                setup(sends[-1].append, lambda cmd, marker: probes[-1].append(cmd), recipe)
            with patch.object(station.world_recipe, "run_server", launch):
                for phase in (1, 2):
                    station.exercise(self.home, dict(functions=["practice:kits"]), fixture, phase, token, {})
            self.assertEqual(sends[0][1:], fixture["setup"])
            self.assertEqual(sends[1], [sends[0][0]])
            self.assertTrue(sends[1][0].startswith("forceload add "))
            for test in fixture["checks"].values():
                self.assertIn("execute " + test, probes[0])
                self.assertIn("execute " + test, probes[1])

    def test_cache_reuses_exact_bytes_and_rejects_corruption(self):
        server = self.home / "server"
        server.mkdir()
        for name in ("server.jar","fabric-server-launch.jar"):
            (server / name).write_bytes(b"jar")
        def build(runtime, dest, *args, **kwargs):
            dest.write_bytes(b"verified")
        with patch.object(station.field_day, "build", side_effect=build) as builder:
            archive = station.baseline(server, "hammer", {}, {})
            self.assertEqual(station.baseline(server, "hammer", {}, {}), archive)
            builder.assert_called_once()
            archive.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "modified"):
                station.baseline(server, "hammer", {}, {})

    def test_record_failed_second_server_without_converting_to_timing(self):
        with wb.database() as con:
            con.execute("INSERT INTO queue VALUES (?, ?, ?)", ("a"*32, "PASS", json.dumps(self.job)))
        archive = self.home / "base.zip"
        archive.write_bytes(b"archive")
        def copy(_, world, *args):
            world.mkdir()
            recipe = dict(name="Field Day", id="field-day", seed=7723119, loaderVersion="1",
                          jarSha512={}, stations=["hammer"], mods=["fabric-api","hammer"])
            (world / "world-recipe.json").write_text(json.dumps(recipe))
            (world / "level.dat").write_bytes(b"data")
        def exercise(server, recipe, scenario, number, token, state):
            (server / "logs").mkdir(exist_ok=True)
            (server / "logs/latest.log").write_text(" - fabricloader 1\n")
            if number == 2:
                state["at"] = "mining-mode-and-charge"
                raise RuntimeError("sensitive log context")
        with patch.object(station,"prepare",return_value=dict(fabricloader="1")), \
             patch.object(station,"baseline",return_value=archive), \
             patch.object(station.world_recipe,"copy_world",copy), \
             patch.object(station,"exercise",exercise):
            with self.assertRaises(RuntimeError):
                station.run("a"*32)
        case = analysis.triage("hammer")["items"][0]
        self.assertIn("mining-mode-and-charge", case["case"])
        self.assertIn("phase-2.log", case["next"])
        self.assertNotIn("sensitive", json.dumps(case))
        with self.assertRaises(ValueError):
            evidence.timing(case["id"], case["id"])

    def test_coverage_separates_builds_and_restarts_and_retains_failures(self):
        project = {"hammer": dict(kind="mod", targets=[station.TARGET])}
        builds = [dict(self.spec, targets=[station.TARGET], outcome="PASS")]
        run = dict(self.spec, id="hot", players=0, target=station.TARGET, outcome="PASS")
        for head, results, expected in [("a", [], "UNTESTED"), ("a+dirty", [run], "STALE"),
                                        ("b", [run], "STALE"), ("a", [run], "PASS"),
                                        ("a", [run, dict(run, outcome="FAIL")], "MIXED")]:
            row, = wb.coverage(project, {"hammer":head}, builds, results, [], [], [])
            self.assertEqual(row["restartStatus"], expected)
            self.assertEqual(bool(row["builds"]), head == "a")
            self.assertFalse(row["multiplayer"])

    def test_control_requires_identical_follower_and_bounded_reunion(self):
        dog = "db1a0ce2-a2af-4854-a369-aa3f153f39a4"
        old = f"Field Day catch-up would fail previous check: Unexpected owned dog count 3 at tick 48 dog={dog}\n"
        back = f"Field Day exercised catch-up reunion {dog} at tick 58"
        self.assertEqual(evidence.reunion(old + back)["returnedTick"], 58)
        for log in (old, back, back + old, old + back.replace("db1", "dd1"), old + back.replace("58","249")):
            with self.assertRaises(ValueError):
                evidence.reunion(log)

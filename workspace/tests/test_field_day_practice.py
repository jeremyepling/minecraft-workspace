"""Data and datapack contracts. Live player behavior is covered by practice_probe."""
import copy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from playtest import field_day, practice, world_recipe


class PracticeWorldTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def test_exercises_have_distinct_kits_and_matching_spawn_on_all_targets(self):
        worlds = {
            "hammer": ("Hammer Proving Grounds", "hammer:hammer"),
            "block_and_brush": ("Block & Brush Workshop", "block_and_brush:paintbrush"),
            "florafauna": ("FloraFauna Gardens", "florafauna:resonant_bloom"),
            "frenchies": ("Frenchies Training Grounds", "frenchies:frenchie_spawn_egg"),
        }
        for mod, (name, tool) in worlds.items():
            spec = practice.world(mod)
            self.assertEqual(name, spec["name"])
            self.assertGreaterEqual(len(spec["stations"]), 5)
            self.assertEqual(tool, spec["stations"][0]["kit"][0])
            for version in json.loads(field_day.LAYOUT.read_text())["targets"]:
                for loader in ("fabric", "neoforge"):
                    for station in spec["stations"]:
                        with self.subTest(mod=mod, target=(version, loader), exercise=station["id"]):
                            recipe = field_day.resolve(version, loader, {mod}, exercise=station["id"])
                            self.assertEqual(recipe["name"], name)
                            self.assertEqual(recipe["id"], "field-day")
                            self.assertEqual(recipe["stations"], [mod])
                            self.assertEqual(recipe["practice"]["exercise"], station["id"])
                            x, y, z = station["origin"]
                            self.assertEqual(recipe["spawn"], [x, y, z + 4])
                            self.assertEqual(2, len(station["variants"]))
                            for sign in practice.signs(station).values():
                                self.assertEqual(len(sign), 4)
                                self.assertTrue(all(len(line) <= 15 for line in sign))
                            self.assertEqual(len({v["action"] for v in station["variants"]}), 2)

    def test_invalid_station_cannot_inject_commands_or_overlap_another_station(self):
        original = practice.world("hammer")
        for field, value in (
            ("id", "../foreign"), ("id", "veins"), ("origin", [20, 64, -8]),
            ("title", "Danger\nsay hi"), ("retry", "Too many words " * 5),
            ("kit", ["hammer:hammer\nsay hi"]), ("kit", ["minecraft:stone 65"]),
            ("kit", ["minecraft:air"] * 10), ("supplies", ["frenchies:dog_bed"]),
            ("plots", [dict(block="minecraft:stone", bounds=[0, 63, -3, 6, 63, -3])]),
            ("plots", [dict(block="minecraft:stone", bounds=[0, 63, -3, 0, 64, 0])]),
            ("risks", ["none"]), ("variants", []),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                spec = copy.deepcopy(original)
                spec["stations"][0][field] = value
                practice.validate("hammer", spec)
        with self.assertRaisesRegex(ValueError, "Unknown"):
            field_day.resolve("1.21.1", "neoforge", {"hammer"}, exercise="kennel")

    def test_combined_layout_stays_legacy(self):
        recipe = field_day.resolve("1.21.1", "neoforge", {"hammer", "frenchies"}, ["hammer"])
        self.assertNotIn("practice", recipe)
        self.assertEqual("Field Day", recipe["name"])
        self.assertEqual([0, 64, 6], recipe["spawn"])
        with self.assertRaisesRegex(ValueError, "standalone"):
            field_day.resolve("1.21.1", "neoforge", {"hammer", "frenchies"}, ["hammer"], "quarry")

    def test_export_keeps_welcome_and_resets_but_never_replays_construction(self):
        recipe = field_day.resolve("1.21.1", "neoforge", {"hammer"}, exercise="veins")
        world = self.root / recipe["name"]
        pack = world / "datapacks/field-day"
        practice.prepare(pack, recipe)
        (world / "level.dat").write_bytes(gzip.compress(b"\x01\x00\x0dallowCommands\x00"))
        archive = self.root / "veins.zip"
        world_recipe.export_world(world, archive, recipe)
        with zipfile.ZipFile(archive) as source:
            self.assertFalse(any(n.endswith(("assemble_practice.mcfunction", "tick.json", "load.json"))
                                 for n in source.namelist()))
        for run in ("session-1", "session-2"):
            session = self.root / run
            world_recipe.copy_world(archive, session, "1.21.1", "neoforge", ["hammer"])
            data = session / "datapacks/field-day/data/practice"
            trigger = json.loads((data / "advancement/welcome.json").read_text())
            self.assertEqual("practice:welcome", trigger["rewards"]["function"])
            welcome = (data / "function/welcome.mcfunction").read_text().splitlines()
            self.assertIn("unless data storage practice:arrival initialized", welcome[0])
            self.assertIn("unless data entity @s Inventory[0]", welcome[0])
            self.assertIn("initialized set value 1b", welcome[1])
            starter = (data / "function/starter.mcfunction").read_text()
            self.assertIn("tp @s 20.5 64 -3.5 180 0", starter)
            self.assertIn("hotbar.0 with hammer:resonant_hammer", starter)
            self.assertNotIn("clear ", starter)
            self.assertTrue((data / "function/reset/veins.mcfunction").is_file())
            with self.assertRaises(FileExistsError):
                world_recipe.copy_world(archive, session, "1.21.1", "neoforge")

    def test_reset_checks_all_cells_and_cargo_before_any_world_write(self):
        for mod in field_day.OWNED:
            for station in practice.world(mod)["stations"]:
                with self.subTest(mod=mod, exercise=station["id"]):
                    lines = list(practice.reset(station))
                    first = next(i for i, line in enumerate(lines) if line.startswith("fill "))
                    guards = "\n".join(lines[:first])
                    self.assertIn("if entity @e[", guards)
                    self.assertIn("LootTable", guards)
                    self.assertIn("unless data storage practice:reset {changed:0b}", guards)
                    self.assertEqual(11 * 9 * 8, guards.count(" id run return run function practice:blocked/container"))
                    self.assertIn("if data block " + practice.coords(station, 5, 70, -3) + " id", guards)
                    self.assertEqual(lines[first:-2], list(practice.restore(station)))
                    for forbidden in ("clear ", "kill ", "give ", "item replace entity", "summon ", "tp ", "practice:arrival"):
                        self.assertFalse(any(line.startswith(forbidden) or (" " + forbidden) in line for line in lines))
                    self.assertEqual(len(practice.stock(station)), sum(line.startswith("item replace block") for line in lines))

    def test_generation_probes_require_the_physical_control_and_restored_floor(self):
        with patch.object(field_day, "inventory", return_value={"hammer": "hammer.jar"}), \
                patch.object(field_day.world_recipe, "build") as build:
            field_day.build(self.root, self.root / "practice.zip", "1.21.1", "neoforge", "java", None,
                            selected=["hammer"], exercise="forge")
        recipe, _, _, prepare, _, verify = build.call_args.args
        pack = self.root / "pack"
        prepare(pack, recipe)
        text = (pack / "data/practice/function/assemble_practice.mcfunction").read_text()
        self.assertIn('setblock 64 64 -8 minecraft:command_block{Command:"function practice:reset/forge"', text)
        self.assertIn("setblock 64 64 -7 minecraft:stone_button[face=wall,facing=south]", text)
        self.assertIn("setworldspawn 60 64 -4 180", text)
        self.assertIn('Reset Station', text)
        sent, probes = [], {}
        verify(sent.append, lambda cmd, key: probes.update({key: cmd}), recipe)
        self.assertIn("LastExecution", probes["forge-reset"])
        self.assertIn("if block 60 63 -11 minecraft:grass_block", probes["forge-reset"])
        self.assertIn("container.0 hammer:hammer[count=1]", probes["forge-stock"])
        self.assertIn("unless data storage practice:arrival initialized", probes["practice-unclaimed"])
        self.assertTrue(any("64 64 -7" in cmd and "powered=true" in cmd for cmd in sent))


if __name__ == "__main__":
    unittest.main()

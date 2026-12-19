import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/playtest"))
import field_day
from world_recipe import copy_world


class FieldDayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_matrix(self):
        self.assertEqual("native", field_day.resolve("1.21.1", "neoforge", {"create", "frenchies"})["create"])
        for version, loader in [("26.1.2", "neoforge"), ("26.3", "neoforge"), ("26.3", "fabric"), ("26.4", "neoforge"), ("26.4.1", "neoforge")]:
            with self.assertRaises(ValueError):
                field_day.resolve(version, loader, {"create", "hammer"})
            kit = field_day.resolve(version, loader, {"hammer"})
            self.assertEqual(["hammer"], list(kit["kits"]))
            self.assertEqual("none", kit["create"])
            self.assertIn("hammer:hammer", "\n".join(field_day.kit_commands(kit)))

    def test_workshop_station_has_all_tools_and_enough_wool_on_every_target(self):
        games = json.loads(field_day.LAYOUT.read_text(encoding="utf8"))["targets"]
        for game in games:
            for loader in ("fabric", "neoforge"):
                with self.subTest(game=game, loader=loader):
                    recipe = field_day.resolve(game, loader, {"builders_workshop"})
                    station = recipe["kits"]["builders_workshop"]
                    for tool in ("mallet", "paintbrush", "sculptors_chisel", "architects_camera",
                                 "camera_clear_lens", "camera_grayscale_lens"):
                        self.assertIn("builders_workshop:" + tool, station["items"])
                    size = next(p["bounds"] for p in station["plots"] if p["block"] == "minecraft:white_wool")
                    x, y, z, u, v, w = map(int, size.split())
                    count = next(i.split()[1] for i in station["items"] if i.startswith("minecraft:blue_wool "))
                    self.assertGreaterEqual(int(count), (u-x+1) * (v-y+1) * (w-z+1))

    def test_unapproved_create_jar_is_rejected_before_launch(self):
        (self.root / "mods").mkdir()
        for key in ["create", "frenchies"]:
            with zipfile.ZipFile(self.root / "mods" / (key + ".jar"), "w") as jar:
                jar.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="{key}"')
        with self.assertRaisesRegex(ValueError, "official Create"):
            field_day.build(self.root, self.root / "world.zip", "1.21.1", "neoforge", "java", self.root)

    def test_modern_packs_exclude_create(self):
        for name in ("addons.json", "addons-26.1.2.json"):
            pack = json.loads((field_day.WORKSPACE / "skills/minecraft-playtest-profile" / name).read_text())
            for mod in pack["modrinth"] + pack["bundledMods"]:
                self.assertFalse(mod["project"].startswith("create"))
                self.assertNotEqual("create_original", mod.get("folder"))

    def test_frenchie_stations_follow_installed_providers(self):
        mods = {"frenchies", "waystones", "balm", "farmersdelight", "sophisticatedbackpacks", "sophisticatedcore"}
        for version in ("1.21.1", "26.1.2", "26.3"):
            self.assertCountEqual(["waystones", "farmersdelight"],
                                  field_day.resolve(version, "fabric", mods)["providers"])
            self.assertCountEqual(["waystones", "farmersdelight", "sophisticatedbackpacks"],
                                  field_day.resolve(version, "neoforge", mods)["providers"])

    def test_dependencies(self):
        with self.assertRaises(ValueError):
            field_day.resolve("1.21.1", "neoforge", {"frenchies", "waystones"})
        with self.assertRaises(ValueError):
            field_day.resolve("26.3", "fabric", {"fabric-api"})

    def test_subset(self):
        jars = {"hammer": "h.jar", "frenchies": "f.jar", "fabric-api": "api.jar"}
        selected, excluded = field_day.select_mods(jars, ["hammer"])
        self.assertEqual({"f.jar"}, excluded)
        self.assertEqual({"hammer", "fabric-api"}, selected.keys())
        with self.assertRaises(ValueError):
            field_day.select_mods(jars, ["florafauna"])
        with self.assertRaises(ValueError):
            field_day.select_mods(jars | {"hammer":"f.jar"}, ["hammer"])

    def test_practice_plots(self):
        for mod, block in [("hammer", "iron_ore"), ("builders_workshop", "white_wool"), ("florafauna", "water")]:
            commands = list(field_day.kit_commands(field_day.resolve("26.3", "fabric", {mod})))
            self.assertTrue(any(line.startswith("fill ") and line.endswith("minecraft:" + block) for line in commands))

    def test_duplicate_id(self):
        (self.root / "mods").mkdir()
        for name in ["one", "two"]:
            with zipfile.ZipFile(self.root / "mods" / (name + ".jar"), "w") as jar:
                jar.writestr("fabric.mod.json", '{"id":"hammer"}')
        with self.assertRaisesRegex(ValueError, "Duplicate mod"):
            field_day.inventory(self.root, "fabric")

    def test_copy(self):
        archive, dest = self.root / "base.zip", self.root / "copy"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("base/world-recipe.json", json.dumps(field_day.resolve("26.3", "fabric", {"hammer"}) | {"name":"base"}))
            z.writestr("base/level.dat", b"sample")
        for version, loader in [("26.4", "fabric"), ("26.3", "neoforge")]:
            with self.assertRaises(ValueError):
                copy_world(archive, dest, version, loader)
        with self.assertRaisesRegex(ValueError, "Baseline contains"):
            copy_world(archive, dest, "26.3", "fabric", ["florafauna"])
        self.assertFalse(dest.exists())
        copy_world(archive, dest, "26.3", "fabric", ["hammer"])
        self.assertEqual(b"sample", (dest / "level.dat").read_bytes())
        with self.assertRaises(FileExistsError):
            copy_world(archive, dest, "26.3", "fabric")
        with zipfile.ZipFile(archive, "a") as z:
            z.writestr("base/../escape", b"x")
        with self.assertRaises(ValueError):
            copy_world(archive, self.root / "unsafe", "26.3", "fabric")
        self.assertFalse((self.root / "escape").exists())

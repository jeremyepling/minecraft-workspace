import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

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
        with self.assertRaisesRegex(ValueError, "Unsupported Field Day target"):
            field_day.resolve("26.4", "fabric", {"hammer"})
        for version, loader in [("26.1.2", "neoforge"), ("26.3", "neoforge"), ("26.3", "fabric"), ("26.4.1", "neoforge")]:
            self.assertEqual(["hammer"], field_day.resolve(version, loader, {"create", "hammer"})["mods"])
            kit = field_day.resolve(version, loader, {"hammer"})
            self.assertEqual(["hammer"], list(kit["kits"]))
            self.assertEqual("none", kit["create"])
            self.assertIn("hammer:hammer", "\n".join(field_day.kit_commands(kit)))

    def test_workshop_station_has_all_tools_and_enough_wool_on_every_target(self):
        games = json.loads(field_day.LAYOUT.read_text(encoding="utf8"))["targets"]
        for game in games:
            for loader in ("fabric", "neoforge"):
                with self.subTest(game=game, loader=loader):
                    recipe = field_day.resolve(game, loader, {"block_and_brush"})
                    station = recipe["kits"]["block_and_brush"]
                    self.assertEqual(station["title"], "Block & Brush")
                    for tool in ("mallet", "paintbrush", "sculptors_chisel", "architects_camera", "architects_sketchbook",
                                 "camera_clear_lens", "camera_grayscale_lens"):
                        self.assertIn("block_and_brush:" + tool, station["items"])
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
                self.assertNotIn(mod["project"], {"lambdynamiclights", "farmers-delight-neoforged",
                                                  "farmers-delight-refabricated", "trinkets-updated"})
                self.assertNotEqual("create_original", mod.get("folder"))

    def test_frenchie_stations_follow_installed_providers(self):
        mods = {"frenchies", "waystones", "balm", "farmersdelight", "sophisticatedbackpacks", "sophisticatedcore"}
        for version in ("1.21.1", "26.1.2", "26.3", "26.4.1"):
            self.assertCountEqual(["waystones"],
                                  field_day.resolve(version, "fabric", mods)["providers"])
            expected = ["waystones"]
            if version == "1.21.1":
                expected.append("farmersdelight")
            if version != "26.4.1":
                expected.append("sophisticatedbackpacks")
            self.assertCountEqual(expected,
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

    def test_runtime_dependencies_do_not_select_stations(self):
        for game in json.loads(field_day.LAYOUT.read_text())["targets"]:
            for loader in ("fabric", "neoforge"):
                with self.subTest(game=game, loader=loader):
                    with self.assertRaisesRegex(ValueError, "--stations"):
                        field_day.resolve(game, loader, field_day.OWNED)
                    for mod in field_day.OWNED:
                        recipe = field_day.resolve(game, loader, field_day.OWNED, [mod])
                        self.assertEqual(recipe["stations"], [mod])
                        self.assertCountEqual(recipe["mods"], field_day.OWNED)
                        self.assertEqual(set(recipe["kits"]), {mod} - {"frenchies"})
        with self.assertRaises(ValueError):
            field_day.resolve("26.3", "fabric", {"hammer"}, ["frenchies"])

    def test_hammer_does_not_import_the_frenchies_adapter(self):
        jars = {"frenchies":"f.jar", "hammer":"h.jar"}
        with patch.object(field_day, "inventory", return_value=jars), patch.object(field_day.world_recipe, "build") as build:
            field_day.build(self.root, self.root / "world.zip", "26.3", "neoforge", "java", None, stations=["hammer"])
            recipe = build.call_args.args[0]
            self.assertEqual(recipe["functions"], ["practice:kits"])
            self.assertEqual(list(recipe["checks"]), ["hammer"])

    def test_neoforge_override_requires_and_records_the_configured_patch(self):
        with patch.object(field_day, "inventory", return_value={"hammer": "hammer.jar"}), \
                patch.object(field_day.world_recipe, "build") as build:
            def generate():
                field_day.build(self.root, self.root / "world.zip", "1.21.1", "neoforge", "java", None,
                                selected=["hammer"], neoforge_version="21.1.268")

            with self.assertRaisesRegex(ValueError, "configured NeoForge 21.1.268"):
                generate()
            build.assert_not_called()
            args = self.root / field_day.world_recipe.neoforge_args("21.1.268")
            args.parent.mkdir(parents=True)
            args.touch()
            generate()
            self.assertEqual(build.call_args.args[0]["loaderVersion"], "21.1.268")

    def test_station_identity_is_checked_before_copy(self):
        archive, dest = self.root / "world.zip", self.root / "copy"
        mods = ["hammer", "frenchies"]
        recipe = field_day.resolve("26.3", "fabric", mods, ["hammer"])
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Field Day/world-recipe.json", json.dumps(recipe))
            z.writestr("Field Day/level.dat", b"sample")
        for areas in (["frenchies"], mods, None):
            with self.assertRaisesRegex(ValueError, "stations"):
                copy_world(archive, dest, "26.3", "fabric", mods, areas)
            self.assertFalse(dest.exists())
        copy_world(archive, dest, "26.3", "fabric", mods, ["hammer"])
        self.assertTrue((dest / "level.dat").exists())

    @unittest.skipUnless(shutil.which("pwsh"), "Requires PowerShell")
    def test_resolver_checks_stations_across_cli_boundary(self):
        archive = self.root / "archive.zip"
        recipe = field_day.resolve("26.3", "fabric", ["hammer", "frenchies"], ["hammer"])
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Field Day/world-recipe.json", json.dumps(recipe))
            z.writestr("Field Day/level.dat", b"sample")
        for area in ("frenchies", "hammer"):
            command = (f"./Resolve-FieldDay.ps1 -Mods frenchies,hammer -Target 26.3 -Loader fabric "
                       f"-Stations {area} -SourceWorld '{archive}' -Destination '{self.root / area}'")
            result = subprocess.run(["pwsh", "-NoProfile", "-Command", command], cwd=field_day.WORKSPACE,
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode == 0, area == "hammer", result.stderr)
            self.assertEqual((self.root / area).exists(), area == "hammer")

    def test_practice_plots(self):
        for mod, block in [("hammer", "iron_ore"), ("block_and_brush", "white_wool"), ("florafauna", "water")]:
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

import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest import refresh_local_mods as refresher


def mod_jar(mod, version, minecraft, loader):
    stream = BytesIO()
    with ZipFile(stream, "w") as jar:
        if loader == "fabric":
            jar.writestr("fabric.mod.json", json.dumps({
                "id": mod, "version": version, "depends": {"minecraft": minecraft},
            }))
        else:
            jar.writestr("META-INF/neoforge.mods.toml", (
                f'[[mods]]\nmodId="{mod}"\nversion="{version}"\n'
                f'[[dependencies.{mod}]]\nmodId="minecraft"\nversionRange="[{minecraft}]"\n'
            ))
    return stream.getvalue()


class RefreshLocalModsTest(unittest.TestCase):
    def fixture(self, minecraft="26.1.2", loader="fabric"):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.pack = root / "playtest.mrpack"
        self.profile = root / "profile"
        self.backups = root / "backups"
        self.minecraft, self.loader = minecraft, loader
        self.mods = self.profile / "mods"
        self.mods.mkdir(parents=True)
        self.new_jars = {}
        self.old_jars = {}
        for mod in sorted(refresher.LOCAL_MODS):
            filename = f"{mod}-{minecraft}-{loader}-2.jar"
            data = mod_jar(mod, "2", minecraft, loader)
            self.new_jars[filename] = data
            (self.mods / filename).write_bytes(data)
            if mod != refresher.BRINE_MOD_ID and (minecraft != "26.1.2" or mod != "block_and_brush"):
                self.old_jars[f"overrides/mods/legacy-{mod}.jar"] = mod_jar(mod, "1", minecraft, loader)
        self.wands = "overrides/mods/BuildingWands_release.jar"
        self.index = {
            "game": "minecraft",
            "formatVersion": 1,
            "versionId": "original-pack-version",
            "dependencies": {"minecraft": minecraft, refresher.LOADER_KEYS[loader]: "original-loader-pin"},
            "files": [{"path": "mods/external.jar", "hashes": {"sha512": "original-addon-pin"}}],
        }

    def write_pack(self, extras=None):
        self.index_bytes = json.dumps(self.index, indent=4).encode() + b"\n"
        self.other_entries = {
            "modrinth.index.json": self.index_bytes,
            self.wands: mod_jar("wands", "1", self.minecraft, self.loader),
            "client-overrides/options.txt": b"saved setting",
            "overrides/config/test.toml": b"shared config",
            **(extras or {}),
        }
        with ZipFile(self.pack, "w") as archive:
            archive.comment = b"archive comment"
            for name, data in (self.other_entries | self.old_jars).items():
                info = ZipInfo(name, (2026, 1, 2, 3, 4, 6))
                info.comment = b"original entry comment"
                archive.writestr(info, data)
        return self.pack.read_bytes()

    def refresh(self):
        return refresher.refresh(self.pack, self.profile, self.minecraft, self.loader, self.backups)

    def assert_rejected(self, error, message):
        original = self.pack.read_bytes()
        with self.assertRaisesRegex(error, message):
            self.refresh()
        self.assertEqual(self.pack.read_bytes(), original)
        self.assertFalse(self.backups.exists())

    def test_refresh_keeps_pins_settings_and_wands_for_each_target(self):
        for minecraft, loader in sorted(refresher.TARGETS):
            with self.subTest(minecraft=minecraft, loader=loader):
                self.fixture(minecraft, loader)
                original = self.write_pack()
                backup = self.refresh()
                self.assertEqual(backup.parent, self.backups)
                self.assertEqual(backup.read_bytes(), original)
                with ZipFile(self.pack) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertEqual(archive.comment, b"archive comment")
                    desired = {
                        f"{'client-overrides' if name.startswith('brine-') else 'overrides'}/mods/{name}": data
                        for name, data in self.new_jars.items()
                    }
                    expected = self.other_entries | desired
                    self.assertEqual({entry: archive.read(entry) for entry in archive.namelist()}, expected)
                    for entry in self.other_entries:
                        self.assertEqual(archive.getinfo(entry).comment, b"original entry comment")
                self.assertIsNone(self.refresh())
                self.assertEqual(list(self.backups.iterdir()), [backup])

    def test_brine_only_updates_client_override_and_preserves_other_installed_mods(self):
        self.fixture("26.3", "neoforge")
        source = self.mods / "brine-26.3-neoforge-2.jar"
        original = self.write_pack()
        install = lambda: refresher.refresh(self.pack, None, self.minecraft, self.loader, self.backups, source)
        self.assertEqual(install().read_bytes(), original)
        with ZipFile(self.pack) as archive:
            contents = {entry: archive.read(entry) for entry in archive.namelist()}
            expected = self.old_jars | self.other_entries | {f"client-overrides/mods/{source.name}": source.read_bytes()}
            self.assertEqual(contents, expected)
        self.assertIsNone(install())

    def test_brine_update_replaces_old_override_by_manifest_even_with_custom_name(self):
        self.fixture("26.3", "neoforge")
        source = self.mods / "brine-26.3-neoforge-2.jar"
        legacy = "client-overrides/mods/old-companion.jar"
        old = self.write_pack({legacy: mod_jar(refresher.LEGACY_BRINE_MOD_ID, "1", self.minecraft, self.loader)})
        backup = refresher.refresh(self.pack, None, self.minecraft, self.loader, self.backups, source)
        self.assertEqual(backup.read_bytes(), old)
        with ZipFile(self.pack) as archive:
            self.assertNotIn(legacy, archive.namelist())
            self.assertEqual(archive.read(f"client-overrides/mods/{source.name}"), source.read_bytes())

    def test_duplicate_brine_overrides_and_old_index_pin_are_not_replaced(self):
        self.fixture()
        legacy = "client-overrides/mods/old-companion.jar"
        data = mod_jar(refresher.LEGACY_BRINE_MOD_ID, "1", self.minecraft, self.loader)
        source = self.mods / "brine-26.1.2-fabric-2.jar"
        self.write_pack({legacy: data, f"client-overrides/mods/{source.name}": source.read_bytes()})
        self.assert_rejected(ValueError, "Multiple overrides for brine")
        self.write_pack({legacy + ".disabled": data})
        self.assert_rejected(ValueError, "Review the disabled brine override")
        self.index["files"].append({"path": f"mods/{refresher.LEGACY_BRINE_MOD_ID}-1.jar", "hashes": {}})
        self.write_pack({legacy: data})
        self.assert_rejected(ValueError, "Local mod is managed by the pack index")

    def test_refuses_wrong_game_or_loader_before_replacing_archive(self):
        for dependencies in ({"minecraft": "26.3", "fabric-loader": "test"},
                             {"minecraft": "26.1.2", "neoforge": "test"},
                             {"minecraft": "26.1.2", "fabric-loader": "test", "neoforge": "test"}):
            with self.subTest(dependencies=dependencies):
                self.fixture()
                self.index["dependencies"] = dependencies
                self.write_pack()
                self.assert_rejected(ValueError, "Expected a Minecraft 26.1.2 fabric Modrinth pack")

    def test_rejects_incompatible_or_ambiguous_profile_jars(self):
        for mod, minecraft, loader, message in (
            ("other_mod", "26.1.2", "fabric", "Expected one local fabric mod ID"),
            ("frenchies", "26.1.2", "fabric", "Filename and mod ID disagree"),
            ("hammer", "26.3", "fabric", "Expected a build for Minecraft 26.1.2"),
            ("hammer", "26.1.2", "neoforge", "Expected one local fabric mod ID"),
        ):
            with self.subTest(mod=mod, minecraft=minecraft, loader=loader):
                self.fixture()
                self.write_pack()
                (self.mods / "hammer-26.1.2-fabric-2.jar").write_bytes(mod_jar(mod, "2", minecraft, loader))
                self.assert_rejected(ValueError, message)
        self.fixture()
        self.write_pack()
        (self.mods / "renamed-duplicate.jar").write_bytes(mod_jar("hammer", "3", "26.1.2", "fabric"))
        # Enumeration order may surface the noncanonical name before the duplicate.
        self.assert_rejected(ValueError, "Multiple enabled jars|Expected the installed build")

    def test_rejects_duplicate_overrides_and_install_path_collisions(self):
        for destination, data, message in (
            ("overrides/mods/renamed-hammer.jar",
             mod_jar("hammer", "3", "26.1.2", "fabric"), "Multiple overrides for hammer"),
            ("server-overrides/mods/HAMMER-26.1.2-FABRIC-2.jar/",
             b"", "Local mod destination collides"),
        ):
            with self.subTest(destination=destination):
                self.fixture()
                self.write_pack({destination: data})
                self.assert_rejected(ValueError, message)

    def test_refuses_index_managed_local_mod_by_name_or_known_hash(self):
        for name in ("block-and-brush-old.jar", "unknown-name.jar"):
            with self.subTest(name=name):
                self.fixture()
                # A second ZIP can have a different timestamp from the installed jar.
                checksum = (hashlib.sha512(self.new_jars["hammer-26.1.2-fabric-2.jar"]).hexdigest()
                            if name == "unknown-name.jar" else "")
                self.index["files"].append({"path": f"mods/{name}", "hashes": {"sha512": checksum}})
                self.write_pack()
                self.assert_rejected(ValueError, "Local mod is managed by the pack index")

    def test_rejects_a_jar_that_disagrees_with_its_installed_build_receipt(self):
        self.fixture()
        self.write_pack()
        receipts = self.profile / ".playtest-builds"
        receipts.mkdir()
        (receipts / "hammer.sha512").write_text("stale checksum")
        self.assert_rejected(ValueError, "differs from its build receipt")

    def test_failed_final_replace_keeps_original_and_backup(self):
        self.fixture()
        original = self.write_pack()
        with patch.object(refresher.os, "replace", side_effect=PermissionError("pack locked")):
            with self.assertRaisesRegex(PermissionError, "pack locked"):
                self.refresh()
        self.assertEqual(self.pack.read_bytes(), original)
        backups = list(self.backups.iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), original)

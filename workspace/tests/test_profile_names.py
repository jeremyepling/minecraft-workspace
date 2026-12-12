import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

workspace = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(workspace / "skills/minecraft-playtest-profile/scripts"))
sys.path.insert(0, str(workspace))
from tools.playtest import sync_jar as updater
from export_mrpack import installed_changes


class ProfileNamesTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.profile = self.root / "26.1.2 Fabric"
        self.mods = self.profile / "mods"
        self.mods.mkdir(parents=True)
        self.receipts = self.profile / ".playtest-builds"
        self.receipts.mkdir()

    def jar(self, path, mod="hammer", version="1", loader="fabric"):
        with ZipFile(path, "w") as jar:
            if loader == "fabric":
                jar.writestr("fabric.mod.json", f'{{"id":"{mod}","version":"{version}"}}')
            else:
                jar.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="{mod}"\nversion="{version}"')
            if mod == "florafauna":
                jar.writestr("assets/florafauna/blockstates/storage_anchor.json", "")
        return path

    def test_current_name_with_identical_bytes_and_upstream_exception(self):
        for mod in ("hammer", "florafauna", "frenchies", "builders_workshop", "wands"):
            source = self.jar(self.root / (mod + "_upstream.jar"), mod)
            old = self.mods / (mod + "-old.jar")
            old.write_bytes(source.read_bytes())
            updater.replace_enrolled("fabric", source, self.profile, {mod})
            expected = source.name if mod == "wands" else f"{mod}-26.1.2-fabric-1.jar"
            self.assertEqual((self.mods / expected).read_bytes(), source.read_bytes())
            self.assertFalse(old.exists())
            self.assertEqual((self.receipts / f"{mod}.sha512").read_text(), updater.digest(source))

    def test_neoforge_export_uses_metadata_and_target(self):
        jar = self.jar(self.root / "frenchies-26.1-0.0.6.jar", "frenchies", "0.0.16", "neoforge")
        self.assertEqual(updater.pack_filename(jar, "26.3", "neoforge"), "frenchies-26.3-neoforge-0.0.16.jar")

    def test_collision_preserves_both_files(self):
        source = self.jar(self.root / "incoming.jar")
        old = self.jar(self.mods / "old.jar")
        other = self.jar(self.mods / "hammer-26.1.2-fabric-1.jar", "another")
        with self.assertRaises(FileExistsError):
            updater.replace_enrolled("fabric", source, self.profile, {"hammer"})
        self.assertEqual(updater.mod_ids(other, "fabric"), {"another"})
        self.assertTrue(old.exists())

    def test_failed_install_restores_old_name(self):
        old = self.jar(self.mods / "old.jar")
        target = self.mods / "new.jar"
        with patch.object(updater.os, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                updater.install(self.root / "incoming.jar", old, target)
        self.assertTrue(old.exists())
        self.assertFalse(target.exists())

    def test_refresh_matches_old_export_and_renamed_local_build_by_id(self):
        old = self.jar(self.root / "old.jar")
        current = self.jar(self.mods / "hammer-26.1.2-fabric-2.jar", version="2")
        new = self.jar(self.root / "hammer-26.1.2-fabric-3.jar", version="3")
        previous = {("mods", old.name): (updater.digest(old), old.read_bytes())}
        desired = {("mods", new.name): (updater.digest(new), new.read_bytes())}
        with self.assertRaises(ValueError):
            installed_changes(self.profile, previous, desired, self.root, "fabric")
        updater.write_receipt(self.receipts, "hammer", updater.digest(current))
        changes = installed_changes(self.profile, previous, desired, self.root, "fabric")
        self.assertIsNone(changes[current])
        self.assertEqual(changes[self.mods / new.name], new.read_bytes())
        self.assertIsNone(changes[self.receipts / "hammer.sha512"])
        current.rename(current.with_suffix(".jar.disabled"))
        with self.assertRaises(ValueError):
            installed_changes(self.profile, previous, desired, self.root, "fabric")

    @unittest.skipUnless(sys.platform == "win32", "Windows profile locking")
    def test_latest_queued_name_wins(self):
        old = self.jar(self.mods / "old.jar")
        error = PermissionError()
        error.winerror = 32
        with patch.object(updater, "install", side_effect=error), patch.object(updater.subprocess, "Popen"):
            for version in ("2", "3"):
                source = self.jar(self.root / "build.jar", version=version)
                updater.sync("fabric", source, self.profile, required_id="hammer")
        updater.finish_pending(self.profile, "hammer", "fabric", old)
        self.assertEqual(list(self.mods.glob("*.jar")), [self.mods / "hammer-26.1.2-fabric-3.jar"])
        self.assertEqual((self.receipts / "hammer.sha512").read_text(), updater.digest(source))

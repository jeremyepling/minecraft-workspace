"""Test the private Brine overlay without reading a real profile."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "playtest"))
import sync_ultimate_brine as sync
from sync_jar import LEGACY_BRINE_MOD_ID


class BrineOverlay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.pack = self.root / "pack"
        self.mods = self.pack / "mods"
        self.mods.mkdir(parents=True)
        (self.root / "Pinned").mkdir()
        self.pins = self.root / "pins.json"
        self.pins.write_text('{"hammer.jar":"existing"}')
        loader = "neoforge-21.1.268"
        (self.pack / "manifest.json").write_text(json.dumps({
            "name":"Create Ultimate Selection 2", "minecraft":{"version":"1.21.1","modLoaders":[{"id":loader}]}}))
        (self.pack / "minecraftinstance.json").write_text(json.dumps({
            "installedModpack":{"addonID":1324409}, "baseModLoader":{"name":loader},
            "guid":"bf86adaf-87dd-42b1-bf30-0dfa671bb520","isEnabled":True,"isValid":True,
            "gameVersion":"1.21.1","installedAddons":[]}))
        self.source = self.jar("0.1.1")

    def jar(self, v, mod="brine"):
        p = self.root / f"{mod}-1.21.1-neoforge-{v}.jar"
        with ZipFile(p, "w") as jar:
            jar.writestr("META-INF/neoforge.mods.toml",
                         f'[[mods]]\nmodId="{mod}"\nversion="{v}"\n'
                         f'[[dependencies.{mod}]]\nmodId="minecraft"\nversionRange="[1.21.1]"\n')
        return p

    def install(self, source=None):
        return sync.publish(self.root, self.pack, source or self.source)

    def test_refresh_and_verify(self):
        self.install()
        self.install()
        upgrade = self.jar("0.1.2")
        sha = self.install(upgrade)
        self.assertEqual([upgrade.name], [p.name for p in self.mods.iterdir()])
        self.assertEqual(json.loads(self.pins.read_bytes()), {"hammer.jar":"existing", upgrade.name:sha})
        self.assertEqual(sync.digest(self.mods / upgrade.name), sha)
        with self.assertRaisesRegex(RuntimeError,"downgrade"):
            self.install()

    def test_disabled_or_changed(self):
        path = self.mods / (self.source.name + ".disabled")
        path.touch()
        with self.assertRaisesRegex(RuntimeError,"Disabled"):
            self.install()
        path.unlink()
        self.install()
        with ZipFile(self.mods / self.source.name,"a") as jar:
            jar.writestr("extra","changed")
        with self.assertRaisesRegex(RuntimeError,"Unrecognized"):
            self.install()

    def legacy_pin(self):
        prior = self.jar("0.1.7", LEGACY_BRINE_MOD_ID)
        (self.mods / prior.name).write_bytes(prior.read_bytes())
        (self.root / "Pinned" / prior.name).write_bytes(prior.read_bytes())
        self.pins.write_text(json.dumps({"hammer.jar": "existing", prior.name: sync.digest(prior)}))
        return prior

    def test_upgrade_migrates_both_the_installed_jar_and_the_pin(self):
        prior = self.legacy_pin()
        upgrade = self.jar("0.1.8")
        sha = self.install(upgrade)
        self.assertEqual(list(self.mods.iterdir()), [self.mods / upgrade.name])
        self.assertEqual(list((self.root / "Pinned").iterdir()), [self.root / "Pinned" / upgrade.name])
        self.assertEqual(json.loads(self.pins.read_bytes()), {"hammer.jar": "existing", upgrade.name: sha})
        self.assertEqual(len(list(self.root.glob(f"Backup-brine-*/*-{prior.name}"))), 2)
        self.assertEqual(self.install(upgrade), sha)

    def test_rollback(self):
        prior = self.legacy_pin()
        previous = self.pins.read_bytes()
        replace = sync.os.replace
        def fail_pin(src, dest):
            if dest == self.pins:
                raise OSError("locked")
            replace(src,dest)
        with patch.object(sync.os,"replace",side_effect=fail_pin), self.assertRaisesRegex(OSError,"locked"):
            self.install(self.jar("0.1.8"))
        self.assertEqual(previous, self.pins.read_bytes())
        self.assertEqual(list(self.mods.iterdir()), [self.mods / prior.name])
        self.assertEqual((self.mods / prior.name).read_bytes(), prior.read_bytes())
        self.assertEqual(list((self.root / "Pinned").iterdir()), [self.root / "Pinned" / prior.name])
        self.assertEqual((self.root / "Pinned" / prior.name).read_bytes(), prior.read_bytes())

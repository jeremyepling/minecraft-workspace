"""Test the private Studio overlay without reading a real profile."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "playtest"))
import sync_ultimate_studio as sync


class StudioOverlay(unittest.TestCase):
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

    def jar(self, v):
        p = self.root / ("worldstudio_menu-1.21.1-neoforge-" + v + ".jar")
        with ZipFile(p,"w") as jar:
            jar.writestr("META-INF/neoforge.mods.toml",'[[mods]]\nmodId="worldstudio_menu"\nversion="'+v+'"\n')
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

    def test_rollback(self):
        self.install()
        previous = self.pins.read_bytes()
        replace = sync.os.replace
        def fail_pin(src, dest):
            if dest == self.pins:
                raise OSError("locked")
            replace(src,dest)
        with patch.object(sync.os,"replace",side_effect=fail_pin), self.assertRaisesRegex(OSError,"locked"):
            self.install(self.jar("0.1.2"))
        self.assertEqual(previous,self.pins.read_bytes())
        self.assertEqual([self.source.name],[p.name for p in self.mods.iterdir()])
        self.assertEqual(sync.digest(self.source),sync.digest(self.mods / self.source.name))

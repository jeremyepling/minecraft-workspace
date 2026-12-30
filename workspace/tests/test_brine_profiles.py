"""Personal enrollment must never touch the real launcher database or mods folder."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest import brine_profiles as registry


class PersonalProfiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pack = self.root / "profiles/Riverside-0.1.1"
        (self.pack / "mods").mkdir(parents=True)
        self.config = self.root / "profiles.json"
        db = sqlite3.connect(self.root / "app.db")
        db.executescript("""
          CREATE TABLE instances(path, install_stage, applied_content_set_id);
          CREATE TABLE instance_content_sets(id, game_version, loader);
          INSERT INTO instances VALUES ('Riverside-0.1.1','installed',3);
          INSERT INTO instance_content_sets VALUES (3,'1.21.1','neoforge');
        """)
        db.close()

    def cli(self, *args):
        with patch.object(registry, "CONFIG", self.config), patch.object(sys, "argv", ["cli", *args]):
            registry.main()

    def test_register_update_and_remove(self):
        self.cli("register", "riverside", str(self.pack))
        self.cli("register", "riverside", str(self.pack))
        entry, = registry.profiles(json.loads(self.config.read_text()))
        self.assertEqual(entry, dict(key="riverside", game="1.21.1", loader="neoforge", path=str(self.pack)))
        src = self.root / "brine-1.21.1-neoforge-0.1.8.jar"
        with ZipFile(src, "w") as jar:
            jar.writestr("brine.properties", "minecraft=1.21.1\nloader=neoforge\nversion=0.1.8")
            jar.writestr("META-INF/neoforge.mods.toml", """
                [[mods]]
                modId="brine"
                version="0.1.8"
                [[dependencies.brine]]
                modId="minecraft"
                versionRange="[1.21.1]"
            """)
        if sys.platform == "win32":
            self.cli("install", "riverside", str(src))
            self.cli("install", "riverside", str(src))
            self.assertEqual((self.pack / "mods" / src.name).read_bytes(), src.read_bytes())
        self.cli("remove", "riverside")
        self.assertEqual(json.loads(self.config.read_text()), {})

    def test_reject_reserved_duplicate_bad_keys_and_missing_loader(self):
        for key in ["ultimate", "fabric-263", "../bad", "Two Words"]:
            with self.assertRaises(ValueError):
                registry.profiles({key: str(self.pack)})
        with self.assertRaises(ValueError):
            registry.profiles({"one": str(self.pack), "two": str(self.pack)})
        with patch.object(registry, "target", return_value=("1.20.1", "neoforge")):
            with self.assertRaises(ValueError):
                registry.profiles({"unsupported": str(self.pack)})
        (self.pack / "install-journal.json").touch()
        with self.assertRaises(ValueError):
            registry.profiles({"busy": str(self.pack)})

    def test_curseforge_profile(self):
        folder = self.root / "My pack"
        (folder / "mods").mkdir(parents=True)
        file = folder / "minecraftinstance.json"
        file.write_text(json.dumps(dict(gameVersion="1.21.1", isValid=True, isEnabled=True,
                                        baseModLoader=dict(name="neoforge-21.1.268"))))
        self.assertEqual(registry.target(folder), ("1.21.1", "neoforge"))
        file.write_text(json.dumps(dict(isValid=True, isEnabled=False)))
        with self.assertRaises(ValueError):
            registry.target(folder)

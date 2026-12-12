import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest.client_settings import apply_preferences, client_settings, preferences


class ClientSettingsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        master = root / "Master.txt"
        master.write_text("key_jump:key.keyboard.j\nkey_extra:key.keyboard.x\n"
                          "key_key.jei.focusSearch:key.keyboard.unknown\n"
                          "key_key.jei.quickMove:key.keyboard.unknown\n")
        env = patch.dict(os.environ, MINECRAFT_KEYBIND_MASTER=str(master))
        env.start()
        self.addCleanup(env.stop)
        self.snapshot = root / "settings"
        self.snapshot.mkdir()
        self.options = self.snapshot / "options.txt"
        self.raw = (b"version:99\r\nguiScale:0\r\nbobView:true\r\nlastServer:private\r\n"
                    b"key_jump:key.keyboard.space\r\nkey_custom:key.keyboard.g\r\n"
                    b"key_key.jei.focusSearch:key.keyboard.unknown\r\n"
                    b"key_key.jei.quickMove:key.mouse.left:SHIFT\r\n")
        self.options.write_bytes(self.raw)

    def test_apply_preserves_local_keys_and_backup(self):
        for _ in range(2):
            apply_preferences(self.options, "1.21.1", "neoforge")
        backup, = self.snapshot.glob("*.bak")
        self.assertEqual(backup.read_bytes(), self.raw)
        data = self.options.read_bytes()
        for line in [b"guiScale:4", b"bobView:false", b"key_jump:key.keyboard.j",
                     b"key_custom:key.keyboard.g", b"key_key.jei.focusSearch:key.keyboard.f:CONTROL",
                     b"key_key.jei.quickMove:key.mouse.left:SHIFT", b"lastServer:private"]:
            self.assertIn(line, data.split(b"\r\n"))
        self.assertNotIn(b"key_extra", data)

    def test_export(self):
        (self.snapshot / "options-private.bak").write_bytes(self.raw)
        for loader in ("fabric", "neoforge"):
            settings = client_settings(self.snapshot, "26.1.2", loader)
            self.assertEqual(set(settings), {"options.txt"})
            data = settings["options.txt"].decode()
            self.assertNotIn("lastServer", data)
            self.assertIn("version:4790", data)
            for action, key in (("focusSearch", "f"), ("toggleOverlay", "o")):
                binding = f"key_key.jei.{action}:key.keyboard.{key}"
                if loader == "fabric":
                    self.assertIn(binding, data.splitlines())
                    self.assertIn(f"jei_modifiers_key.jei.{action}:2", data)
                    self.assertIn("jei_modifiers_key.jei.quickMove:1", data)
                    self.assertIn("key_extra:key.keyboard.x", data)
                else:
                    self.assertIn(binding + ":CONTROL_OR_COMMAND", data)
                    self.assertNotIn("jei_modifiers_", data)
        self.assertEqual(self.options.read_bytes(), self.raw)

    def test_older_fabric_and_no_jei(self):
        original = ["key_key.jei.focusSearch:key.keyboard.k"]
        self.assertIn(original[0], preferences(original, "1.21.11", "fabric"))
        self.assertEqual(preferences([], "26.1.2", "fabric"), ["bobView:false", "guiScale:4"])


if __name__ == "__main__":
    unittest.main()

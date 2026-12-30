"""Offline negative controls for Invoke-ProfileProbe.ps1."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/playtest/profile_probe"))
import profile_probe as probe


class ProfileProbeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.game = self.root / "game"
        self.archive = self.root / "input.zip"

    def pack(self, name="mods/demo.jar", data=b"expected", extra=False):
        manifest = {"name": "Personal 26.1.2 Fabric",
                    "minecraft": {"modLoaders": [{"id": "fabric-0.20.1", "primary": True}]},
                    "sha512": {name: hashlib.sha512(b"expected").hexdigest()}}
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("manifest.json", json.dumps(manifest))
            z.writestr("overrides/" + name, data)
            if extra:
                z.writestr("overrides/mods/extra.jar", b"unexpected")

    def test_unreviewed_pack_rejected(self):
        self.pack()
        with self.assertRaisesRegex(ValueError, "Review official"):
            probe.stage(self.archive, self.game, "fabric")
        self.assertFalse(self.game.exists())

    @patch.object(probe.workbench_packs, "plan", return_value={"pack": "Personal 26.1.2 Fabric"})
    def test_private_inputs(self, _):
        self.pack()
        with self.assertRaisesRegex(ValueError, "Unexpected profile"):
            probe.stage(self.archive, self.game, "neoforge")
        self.pack(extra=True)
        with self.assertRaisesRegex(ValueError, "archive contents"):
            probe.stage(self.archive, self.game, "fabric")
        self.pack("../escape")
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            probe.stage(self.archive, self.root / "unsafe", "fabric")
        self.assertFalse((self.root / "escape").exists())
        self.pack(data=b"wrong")
        with self.assertRaisesRegex(ValueError, "Hash mismatch"):
            probe.stage(self.archive, self.root / "wrong", "fabric")
        self.pack()
        probe.stage(self.archive, self.game, "fabric")
        self.assertEqual((self.game / "mods/demo.jar").read_bytes(), b"expected")
        with self.assertRaises(FileExistsError):
            probe.stage(self.archive, self.game, "fabric")

    def test_production_and_phase_evidence(self):
        save = self.game / "saves/ProfileProbe"
        save.mkdir(parents=True)
        (save / "level.dat").touch()
        result = self.game / "probe-reopen.txt"
        result.write_text("PASS profileprobe fresh\n")
        log = self.game / "launch-reopen.log"
        markers = ["Minecraft playtest: all sound muted", "Minecraft playtest: mouse capture blocked, window hidden",
                   "Assuming we're launching production.", "NeoForge 26.1.2.130 (neoforge)", "Minecraft 26.1.2 (minecraft)"]
        log.write_text("\n".join(markers))
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            probe.verify(self.game, "neoforge", "reopen")
        result.write_text("PASS profileprobe reopen\n")
        for missing in markers:
            log.write_text("\n".join(x for x in markers if x != missing))
            with self.assertRaisesRegex(RuntimeError, "Missing launch evidence"):
                probe.verify(self.game, "neoforge", "reopen")
        log.write_text("\n".join(markers))
        probe.verify(self.game, "neoforge", "reopen")


if __name__ == "__main__":
    unittest.main()

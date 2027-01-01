import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest import riverside_comparison as comparison

GUARD = "Minecraft playtest: all sound muted\nMinecraft playtest: mouse capture blocked, window hidden\n"
GUARD += "RIC-PROBE 1s joined phase=2 seed=6205069\nRIC-PROBE 2s recipes captured=123\n"
PASS = """RIC-PROBE 200s PASS new world + survival bootstrap + save + reopen + save
RIC-PROBE 201s phase 9
Stopping!
Profile: MEDIUM
Distant Horizons, Version: 3.5.0
Using shaderpack: ComplementaryReimagined_r5.10.zip
"""
FAIL = """RIC-PROBE 234s phase 7
RIC-PROBE 243s FAIL java.lang.reflect.InvocationTargetException
Caused by: java.lang.IllegalStateException: Cannot get config value before config is loaded.
    at TRANSFORMER/neoforge@21.1.268/net.Config.getRaw(Config.java:14)
    at TRANSFORMER/create_submarine@3.4.9/com.HullStrengthConfig.globalCap(Config.java:260)
"""


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.candidate = self.root / "candidate"
        self.baseline = self.root / "baseline"
        self.profile = self.root / "live"
        self.mods = self.profile / "mods"
        self.mods.mkdir(parents=True)
        self.pack = dict(game="1.21.1", loader="neoforge-21.1.268", mods=[])
        self.updates = {"florafauna": dict(version="0.0.15", previous="0.0.14")}
        for path, version in ((self.baseline, "0.0.14"), (self.candidate, "0.0.15")):
            name = f"florafauna-1.21.1-neoforge-{version}.jar"
            data = version.encode()
            digest = hashlib.sha256(data).hexdigest()
            (path / "mods").mkdir(parents=True)
            (path / "mods" / name).write_bytes(data)
            if path == self.baseline:
                self.pack["mods"].append(dict(name=name, sha256=digest))
                (self.mods / name).write_bytes(data)
            manifest = dict(clientProbe="same", version=path.name,
                            minecraft=dict(version="1.21.1", modLoaders=[dict(id=self.pack["loader"], primary=True)]),
                            content={"mods/" + name: digest, "saves/Riverside/level.dat": version})
            (path / "manifest.json").write_text(json.dumps(manifest))
            (path / "test.log").write_text(GUARD + FAIL)

    def compare(self, log):
        (self.baseline / "test.log").write_text(GUARD + log)
        return comparison.compare(self.candidate, self.baseline, self.pack, self.updates, self.profile, lambda path: True)["diagnosis"]

    def test_phase_cause_and_frames_are_required(self):
        self.assertEqual(self.compare(FAIL.replace("234s", "223s")), "baseline-match")
        for change in (("phase 7", "phase 3"), ("globalCap", "unrelated"), ("Cannot", "Could not")):
            self.assertEqual(self.compare(FAIL.replace(*change)), "baseline-different")
        self.assertEqual(self.compare(PASS), "candidate-only")
        self.assertEqual(self.compare("RIC-PROBE 200s PASS new world"), "unproven")
        self.assertEqual(self.compare("RIC-PROBE 200s phase 7"), "unproven")
        self.assertEqual(self.compare(FAIL.split("Caused by")[0]), "unproven")

    def test_refuse_same_log_wrong_installed_bytes_or_different_probe(self):
        with self.assertRaises(ValueError):
            self.compare(FAIL)
        installed, = self.mods.iterdir()
        installed.write_bytes(b"mismatched")
        with self.assertRaisesRegex(ValueError, "Installed bytes"):
            self.compare("RIC-PROBE 200s PASS new world")
        manifest = self.baseline / "manifest.json"
        manifest.write_text(manifest.read_text().replace("same", "other"))
        with self.assertRaisesRegex(ValueError, "Control or probe"):
            self.compare("RIC-PROBE 200s PASS new world")

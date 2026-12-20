import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_dependencies as deps


class DependencyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "hammer"
        (self.folder / ".git").mkdir(parents=True)
        self.home = Path(temp.name) / "workspace"
        self.home.mkdir()
        self.enterContext(patch.object(deps.wb, "HOME", self.home))
        self.enterContext(patch.object(deps, "projects", return_value={"hammer": {"checkout": "hammer"}}))
        self.revision = {"hammer": "a" * 40}
        self.enterContext(patch.object(deps.ecosystem, "snapshot", return_value=self.revision))
        self.fetch = self.enterContext(patch.object(deps, "fetch", side_effect=AssertionError("offline")))
        self.target("26.3-fabric", "minecraft_version=26.3\nfabric_api_version=0.9+26.3")
        (self.folder / "gradle").mkdir()
        (self.folder / "fabric.gradle").write_text("apply from: rootProject.file('gradle/fabric.gradle')")
        (self.folder / "gradle/fabric.gradle").write_text("def loader = findProperty('fabric_loader_version') ?: '0.19.5'")

    def target(self, name, text):
        path = self.folder / "versions" / name / "gradle.properties"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_local_cache_and_invalidation(self):
        self.assertEqual("UNKNOWN", deps.report("hammer")["status"])
        self.fetch.side_effect = {deps.API: ["0.10+26.3", "0.9+26.3", "0.11+26.3.1"],
            deps.LOADER + "26.3": [{"loader": {"version": "0.19.5", "stable": True}},
                                   {"loader": {"version": "0.20.0", "stable": False}}]}.__getitem__
        result, = deps.dependencies(refresh=True)
        self.assertEqual("REVIEW", result["status"])
        loader, api = result["items"]
        self.assertEqual(("0.19.5", "PASS"), (loader["installed"], loader["status"]))
        self.assertEqual("0.10+26.3", api["candidate"])
        self.assertEqual(result, deps.report("hammer"))
        with patch.object(deps.wb, "now", return_value="2099-01-01T00:00:00+00:00"):
            self.assertEqual("UNKNOWN", deps.report("hammer")["status"])
        self.revision["hammer"] = "b"*40
        self.assertEqual("UNKNOWN", deps.report("hammer")["status"])
        self.revision["hammer"] += "+dirty"
        self.assertEqual("BLOCKED", deps.report("hammer")["status"])
        self.assertEqual(2, self.fetch.call_count)

    def test_bad_metadata_and_cache(self):
        self.fetch.side_effect = lambda url: "Metadata request failed"
        result, = deps.dependencies(refresh=True)
        self.assertEqual("BLOCKED", result["status"])
        deps.cache("hammer").write_text("{")
        self.assertEqual("UNKNOWN", deps.report("hammer")["status"])
        self.assertEqual("BLOCKED", deps.report("absent")["status"])

    def test_provider_filters_and_compile_fallback(self):
        self.target("26.3-neoforge", "minecraft_version=26.3\nneo_version=26.3.0.101")
        matrix = {"schemaVersion": 1, "aliases": {}, "versions": {
            "26.3": {"accessory": {"both": ["maven.modrinth:project:old"]},
                     "bag": {"compileFrom": "26.1.2"}},
            "26.1.2": {"bag": {"neoforge": ["maven.modrinth:bag:older"]}}}}
        (self.folder / "gradle/providers.json").write_text(json.dumps(matrix))
        rows = [p for p in deps.inventory("hammer", self.folder) if "scope" in p]
        self.assertEqual(3, len(rows))
        self.assertEqual("compile from 26.1.2", rows[-1]["scope"])
        release = dict(id="new", version_type="release", version_number="1.2", date_published="2026",
                       game_versions=["26.3"], loaders=["fabric"])
        sources = {rows[0]["source"]: [release, dict(release, id="other", loaders=["quilt"], date_published="2027")]}
        self.assertEqual("new", deps.compare(rows[0], sources)["candidate"])
        self.assertIsNone(deps.compare(rows[1], sources)["candidate"])

    def test_provider_maven_lines(self):
        cases = [
            ("top.theillusivec4.curios:curios-neoforge:18.0.0-beta.2+26.4",
             ["18.0.0-beta+26.4", "18.0.0-beta.2+26.4", "19.0.0+26.5"], "18.0.0-beta.2+26.4"),
            ("net.blay09.mods:balm-common:26.4.0.1",
             ["26.4.0.3", "26.4.2.1", "26.5.0.1"], "26.4.0.3"),
            ("net.blay09.mods:shogi-api:26.4.0.1",
             ["26.4.0.12", "26.4.1.2", "26.5.0.1"], "26.4.1.2"),
            ("org.ladysnake.cardinal-components-api:cardinal-components-base:6.1.0",
             ["6.1.3", "6.2.0", "7.0.0"], "6.1.3"),
        ]
        for coordinate, versions, expected in cases:
            with self.subTest(coordinate=coordinate):
                pin = dict(deps.provider("provider", coordinate, "runtime"), target="26.4.1-neoforge")
                self.assertEqual(expected, deps.compare(pin, {pin["source"]: versions})["candidate"])

    def test_lights_gradle_and_neoforge_range(self):
        self.target("1.21.1-neoforge", "minecraft_version=1.21.1\nneo_version=21.1.243")
        matrix = {"schemaVersion": 1, "aliases": {}, "versions": {"1.21.1": {}, "26.3": {}}}
        (self.folder / "gradle/providers.json").write_text(json.dumps(matrix))
        (self.folder / "gradle/shared.gradle").write_text(
            "compileOnly 'dev.lambdaurora.lambdynamiclights:lambdynamiclights-api:4.8.11+1.21.1:mojmap'\n"
            "def dynamicLightsVersion = ['26.3': '4.13.0+26.3'][minecraft_version]")
        pins = list(deps.inventory("frenchies", self.folder))
        self.assertEqual(["4.8.11+1.21.1", "4.13.0+26.3"], [p["installed"] for p in pins if "scope" in p])
        neo = deps.compare(pins[0], {deps.NEO: ["21.1.268", "21.1.269-beta", "21.11.42"]})
        self.assertEqual("21.1.268", neo["candidate"])

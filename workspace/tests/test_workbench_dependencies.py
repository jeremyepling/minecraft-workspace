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
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(deps.wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        projects = {"hammer": {"checkout": "hammer", "modId": "hammer"}}
        self.enterContext(patch.object(deps, "projects", return_value=projects))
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
        self.assertEqual("development", loader["minimum_source"])
        self.assertEqual("0.19.5", loader["minimum"])
        self.assertIsNone(loader["tested"])
        self.assertEqual("0.10+26.3", api["candidate"])
        self.assertEqual(result, deps.report("hammer"))
        legacy = json.loads(deps.cache("hammer").read_text())
        for item in legacy["items"]:
            for field in ("development", "minimum", "supported", "minimum_source"):
                item.pop(field)
        deps.save(legacy)
        self.assertEqual(result, deps.report("hammer"))
        with patch.object(deps.wb, "now", return_value="2099-01-01T00:00:00+00:00"):
            self.assertEqual("UNKNOWN", deps.report("hammer")["status"])
        self.revision["hammer"] = "b"*40
        self.assertEqual("UNKNOWN", deps.report("hammer")["status"])
        self.revision["hammer"] += "+dirty"
        self.assertEqual("BLOCKED", deps.report("hammer")["status"])
        self.assertEqual(2, self.fetch.call_count)

    def test_minimums_separate_from_development(self):
        self.target("26.3-fabric", "minecraft_version=26.3\nfabric_loader_version=0.20.1\n"
                    "fabric_loader_min_version=0.19.5\nfabric_api_min_version=0.8+26.3\nfabric_api_version=0.9+26.3")
        self.target("26.3-neoforge", "minecraft_version=26.3\nneo_version=26.3.0.106\n"
                    "neo_version_range=[26.3.0.101,26.3.1.0)")
        loader, api, neo = deps.report("hammer")["items"]
        self.assertEqual(("0.19.5", "0.20.1"), (loader["minimum"], loader["development"]))
        self.assertEqual(("0.8+26.3", "0.9+26.3"), (api["minimum"], api["development"]))
        self.assertEqual(("26.3.0.101", "26.3.0.106", "[26.3.0.101,26.3.1.0)"),
                         (neo["minimum"], neo["development"], neo["supported"]))

    def test_passed_log_is_independent_of_candidate_and_revision(self):
        log = self.home / "latest.log"
        log.write_text("Loading Minecraft 26.3 with Fabric Loader 0.20.1\n"
                       "\t- fabric-api 0.11+26.3\n\t- hammer 1.2.3\n"
                       "[Server thread/INFO] (Minecraft) All 3 required tests passed :)\n")
        args = dict(mod="hammer", target="26.3-fabric", revision="a"*40,
                    check="mining", evidence=log, passed=True)
        with patch.object(deps.ecosystem, "git", side_effect=lambda folder, *a: a[-1]+" 1"):
            for changes in (dict(passed=False), dict(revision="dirty"), dict(loader="0.19.5"),
                            dict(api="0.9+26.3"), dict(target="26.4-fabric")):
                with self.assertRaises(ValueError):
                    deps.record_runtime(**(args | changes))
            self.assertFalse(deps.wb.DB.exists())
            saved = deps.record_runtime(**args)
            self.assertEqual(saved, deps.record_runtime(**args))
            with self.assertRaises(ValueError):
                deps.record_runtime(**(args | dict(revision="b"*40)))
        self.fetch.side_effect = {deps.API: ["0.12+26.3"],
            deps.LOADER+"26.3": [{"loader": {"version": "0.21.0", "stable": True}}]}.__getitem__
        result, = deps.dependencies(refresh=True)
        self.assertEqual(result, deps.report("hammer"))
        loader, api = result["items"]
        self.assertEqual("0.20.1", loader["tested"]["version"])
        self.assertEqual("0.11+26.3", api["tested"]["version"])
        self.assertEqual("0.12+26.3", api["candidate"])
        self.assertEqual(3, api["tested"]["tests"])
        self.assertTrue(api["tested"]["current"])
        self.assertNotIn("tested", json.loads(deps.cache("hammer").read_text())["items"][0])
        self.revision["hammer"] = "b"*40
        old = deps.report("hammer")["items"][1]
        self.assertFalse(old["tested"]["current"])
        self.assertIsNone(old["candidate"])
        self.assertEqual(saved["sha256"], old["tested"]["sha256"])
        self.assertEqual([saved], deps.runtime_history("hammer", "26.3-fabric"))
        self.assertEqual([], deps.runtime_history("frenchies"))
        self.assertEqual([], deps.runtime_history("hammer", "26.3-neoforge"))

    def test_neoforge_pack_must_show_target_mod_and_success(self):
        log = "Hammer 1.2.3 (hammer)\nNeoForge mod loading, version 26.4.1.3-beta, for MC 26.4.1\nPACK OK"
        versions, count = deps.runtime_versions(log, "26.4.1-neoforge", "hammer", "PACK OK")
        self.assertEqual({"NeoForge": "26.4.1.3-beta"}, versions)
        self.assertIsNone(count)
        for invalid in (log.replace("26.4.1", "26.4"), log.replace("hammer", "other"),
                        log.replace("PACK OK", "BUILD SUCCESSFUL"), log+"\n1 required test failed", log+log):
            with self.assertRaises(ValueError):
                deps.runtime_versions(invalid, "26.4.1-neoforge", "hammer", "PACK OK")
        with self.assertRaises(ValueError):
            deps.runtime_versions(log, "26.4.1-neoforge", "hammer")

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

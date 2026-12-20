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

    def test_wands_stable_is_separate(self):
        self.target("26.3-fabric", "deps.minecraft=26.3\ndeps.fabric-api=1+26.3\nopac = curse.maven:example-123:45")
        self.target("26.4-neoforge", "deps.minecraft=26.4\ndeps.neoforge=26.4.0.25-beta")
        (self.folder / "build.gradle.kts").write_text('fabricLoaderVersion = if (minecraft == "26.4") "0.20.1" else "0.19.2"')
        pins = list(deps.inventory("wands", self.folder))
        self.assertEqual("0.19.2", pins[0]["installed"])
        self.assertEqual("REVIEW", deps.compare(pins[2], {})["status"])
        watch = pins[-1]
        source = {deps.NEO: ["26.4.1.33", "26.4.0.25-beta", "26.4.0.100-rc"]}
        self.assertEqual("PASS", deps.compare(watch, source)["status"])
        source[deps.NEO] += ["26.4.0.40", "26.4.0.32"]
        row = deps.compare(watch, source)
        self.assertEqual(("REVIEW", "26.4.0.32"), (row["status"], row["candidate"]))
        self.assertIn("/165", row["reason"])
        self.assertEqual("26.4.0.40", deps.compare(pins[-2], source)["candidate"])

    def test_provider_filters_and_compile_fallback(self):
        self.target("26.3-neoforge", "minecraft_version=26.3\nneo_version=26.3.0.101")
        matrix = {"schemaVersion": 1, "aliases": {}, "versions": {
            "26.3": {"accessory": {"both": ["maven.modrinth:project:old"]},
                     "bag": {"compileFrom": "26.1.2"}},
            "26.1.2": {"bag": {"neoforge": ["maven.modrinth:bag:older"]}}}}
        (self.folder / "gradle/providers.json").write_text(json.dumps(matrix))
        rows = [p for p in deps.inventory("frenchies", self.folder) if "scope" in p]
        self.assertEqual(3, len(rows))
        self.assertEqual("compile from 26.1.2", rows[-1]["scope"])
        release = dict(id="new", version_type="release", version_number="1.2", date_published="2026",
                       game_versions=["26.3"], loaders=["fabric"])
        sources = {rows[0]["source"]: [release, dict(release, id="other", loaders=["forge"], date_published="2027")]}
        self.assertEqual("new", deps.compare(rows[0], sources)["candidate"])
        self.assertIsNone(deps.compare(rows[1], sources)["candidate"])

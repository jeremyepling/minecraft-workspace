import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from playtest import field_day
from playtest.sync_jar import digest
import workbench as wb
import workbench_fixtures as fixtures
import workbench_persistence as stations
import workbench_queue as queue

TARGET = "26.3-fabric"


class FixtureTest(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(wb, HOME=home, DATA=home / ".workbench",
                                         DB=home / ".workbench/history.sqlite3"))
        self.spec = dict(mod="builders-workshop", target=TARGET, modId="block_and_brush")
        self.archive = queue.baseline(self.spec)
        self.archive.parent.mkdir(parents=True)
        self.runtime = self.archive.parent / "fabric"
        (self.runtime / "mods").mkdir(parents=True)
        loader = self.runtime / "libraries/net/fabricmc/fabric-loader/0.20.1"
        loader.mkdir(parents=True)
        (loader / "fabric-loader-0.20.1.jar").touch()
        for name in ("server.jar", "fabric-server-launch.jar"):
            (self.runtime / name).write_bytes(b"server")
        self.api = self.runtime / "mods/fabric-api.jar"
        self.jar = home / "block_and_brush-26.3-fabric-0.0.89.jar"
        for file, mod in [(self.jar, "block_and_brush"), (self.api, "fabric-api")]:
            with zipfile.ZipFile(file, "w") as z:
                z.writestr("fabric.mod.json", json.dumps(dict(id=mod, version="0.0.89")))
        cached = queue.artifact_path(digest(self.jar))
        cached.parent.mkdir(parents=True)
        shutil.copyfile(self.jar, cached)
        self.jars = {self.jar.name: digest(self.jar), self.api.name: digest(self.api)}
        self.build = dict(name=self.jar.name, sha512=digest(self.jar))
        self.job = dict(spec=dict(self.spec, kind="parity", targets=[TARGET], revision="abc", dirty=None),
                        state="PASS", id="a"*32, kind="parity", mod=self.spec["mod"], artifacts={TARGET:self.build})

    def world(self, archive=None, **changes):
        recipe = field_day.resolve("26.3", "fabric", {"block_and_brush", "fabric-api"})
        recipe.update(loaderVersion="0.20.1", checks={"block_and_brush": "station"},
                      functions=["practice:kits"], installedJars=sorted(self.jars), jarSha512=self.jars)
        recipe.update(changes)
        with zipfile.ZipFile(archive or self.archive, "w") as z:
            z.writestr(recipe["name"] + "/level.dat", b"test")
            z.writestr(recipe["name"] + "/world-recipe.json", json.dumps(recipe))

    def test_read_only_report_never_substitutes_a_combined_or_legacy_world(self):
        for name in ("builders_workshop", "block_and_brush+hammer"):
            self.world(self.archive.with_name(f"Base-{TARGET}-{name}.zip"))
        projects = {"builders-workshop": dict(kind="mod", targets=[TARGET], modId="block_and_brush")}
        before = set(wb.HOME.rglob("*"))
        with patch.object(wb, "catalog", return_value=(projects, [])), \
                patch.object(fixtures.ecosystem, "snapshot", return_value={"builders-workshop":"abc"}), \
                redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit):
            fixtures.main(["--mod", "builders-workshop", "--strict"])
        self.assertEqual(json.loads(output.getvalue())["counts"], {"MISSING":1})
        self.assertEqual(before, set(wb.HOME.rglob("*")))
        self.assertFalse(wb.DB.exists())
        self.assertIn("Invoke-WorkbenchPersistence", fixtures.inspect(self.spec, self.job)["next"])
        with self.assertRaisesRegex(ValueError, "MISSING"):
            queue.consumer(self.job, "prepare", TARGET)

    def test_latest_failed_main_build_cannot_be_masked_by_prior_pass(self):
        self.world()
        projects = {"builders-workshop": dict(kind="mod", targets=[TARGET], modId="block_and_brush")}
        with wb.database() as con:
            for key, state in (("a", "PASS"), ("b", "FAIL")):
                con.execute("INSERT INTO queue VALUES (?, ?, ?)",
                            (key * 32, state, json.dumps({k:v for k,v in self.job.items() if k not in ("state", "id")})))
        with patch.object(wb, "catalog", return_value=(projects, [])), \
                patch.object(fixtures.ecosystem, "snapshot", return_value={"builders-workshop":"abc"}):
            self.assertEqual(fixtures.report()["counts"], {"UNVERIFIED":1})
            self.assertTrue(fixtures.report(source="a"*32)["ready"])
            with self.assertRaisesRegex(ValueError, "passing"):
                fixtures.report(source="b"*32)

    def test_wrong_target_recipe_provider_or_digest_fails_before_copy(self):
        for change, reason in [
            (dict(loader="neoforge"), "loader"),
            (dict(loaderVersion="0.19.5"), "0.20.1"),
            (dict(seed=101), "seed"),
            (dict(mods=["builders_workshop", "fabric-api"]), "Expected only"),
            (dict(stations=["hammer"]), "stations"),
            (dict(mods=["block_and_brush", "fabric-api", "create"]), "Unavailable providers"),
            (dict(providers=["waystones"]), "providers"),
            (dict(jarSha512={}), "JAR hashes"),
            (dict(jarSha512={**self.jars, self.api.name: "0"*128}), "Fabric API JAR"),
            (dict(jarSha512={**self.jars, self.jar.name: "0"*128}), "mod JAR"),
        ]:
            with self.subTest(reason=reason):
                self.world(**change)
                with self.assertRaisesRegex(ValueError, reason):
                    queue.consumer(self.job, "prepare", TARGET)
        self.assertFalse((wb.DATA / "runs").exists())

    def test_cached_world_requires_exact_private_inputs_and_intact_sidecar(self):
        loaded = stations.expected_runtime(self.runtime, "block_and_brush", self.build, self.api.name)
        path = stations.cache_path(self.runtime, "block_and_brush", loaded, self.jars)
        path.parent.mkdir(parents=True)
        self.world(path)
        (path.parent / "sha512").write_text(digest(path))
        spec = queue.consumer(self.job, "prepare", TARGET)
        self.assertEqual(queue.baseline(spec), path)
        result = queue.materialize(dict(id="b"*32, spec=spec), self.job)
        self.assertTrue((Path(result["gameDir"]) / "saves/Field Day/level.dat").is_file())
        (path.parent / "sha512").write_text("0"*128)
        with self.assertRaisesRegex(ValueError, "modified"):
            queue.consumer(self.job, "prepare", TARGET)
        (path.parent / "sha512").write_text(digest(path))
        (self.runtime / "server.jar").write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "MISSING"):
            queue.consumer(self.job, "prepare", TARGET)

    def test_dependent_job_rechecks_build_after_pending_parent_finishes(self):
        self.world(jarSha512={**self.jars, self.jar.name: "0"*128})
        spec = queue.consumer(dict(self.job, state="QUEUED", artifacts={}), "prepare", TARGET)
        with self.assertRaisesRegex(ValueError, "mod JAR"):
            queue.materialize(dict(id="b"*32, spec=spec), self.job)
        self.assertFalse((queue.job_dir("b"*32) / "game/saves").exists())

from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import marketing_library as lib
import workbench as wb
import workbench_marketing as marketing
import workbench_production as prod
import workbench_showcase as showcase


class ProductionTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.multiple(wb, DATA=self.root, DB=self.root / "test.sqlite3"))
        self.tool = self.root / "encoder"
        self.tool.write_bytes(b"test")

    def plan(self, mod):
        brief = marketing.production_brief(mod, "1" * 40, set(), None)
        registry = json.loads((WORKSPACE / "ecosystem.json").read_text())
        project = next(p for p in registry["projects"] if p["key"] == mod)
        brief["starter"] = prod.template(mod, brief, project["marketingPalette"])
        folder = Path(prod.start(mod, brief)["draft"])
        recipe = json.loads((folder / "draft.json").read_text())
        for film in recipe["films"]:
            for name in [film["music"], recipe["thumbnail"], *(c["clip"] for c in film["cuts"])]:
                (folder / name).write_bytes(name.encode())
        (folder / "Outreach.csv").write_bytes(b"private")
        plan = prod.index(mod, folder, folder, self.tool)
        return folder, json.loads(Path(plan["recipe"]).read_text())

    def test_drafts_and_provenance_for_every_mod(self):
        for mod in marketing.PROFILES:
            folder, d = self.plan(mod)
            self.assertEqual([prod.timeline(f)[1] for f in d["films"]], [420, 780])
            self.assertEqual(len(d["sources"]), 9)
            self.assertFalse(d["approved"])
            self.assertNotIn("Outreach.csv", d["sources"])
            info = marketing.production_brief(mod, "2" * 40, {"docs/marketing/production.json"},
                                              lambda _: json.dumps(d))
            self.assertEqual(info["source"], "1" * 40)
            self.assertFalse(info["pinned"])
            self.assertIn("Refresh", info["request"])
            with self.assertRaises(ValueError):
                prod.package(folder, d, {})

    def test_one_drive_restore_and_tamper_detection(self):
        folder, d = self.plan("hammer")
        dest = lib.library("hammer", "sources", d["edition"], self.root / "library")
        self.assertEqual(lib.preserve(folder, dest, d["sources"])["verifiedFiles"], 9)
        self.assertFalse((dest / "Outreach.csv").exists())
        (dest / "shot-1.mp4").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            lib.preserve(folder, dest, d["sources"])
        self.assertEqual((dest / "shot-1.mp4").read_bytes(), b"changed")
        with self.assertRaises(ValueError):
            prod.production("render", "hammer", lambda _: json.dumps(d), library_root=self.root / "library")

    def test_private_snapshots_never_overwrite(self):
        folder, _ = self.plan("hammer")
        dest = self.root / "drive"
        saved = lib.archive("hammer", "private", folder, dest)
        index = json.loads((Path(saved["folder"]) / "archive-sha256.json").read_text())
        self.assertEqual(index["Outreach.csv"], lib.digest(folder / "Outreach.csv"))
        with self.assertRaises(ValueError):
            lib.archive("hammer", "private", folder, dest)

    def test_marketing_recovery_is_scoped_checked_and_repeatable(self):
        import workbench_media_backup as snapshots
        library = self.root / "drive"
        self.plan("hammer")
        self.plan("florafauna")
        source = self.root / "marketing/hammer/first/Launch-plan.md"
        source.parent.mkdir(parents=True)
        source.write_text("Launch plan")
        receipt = snapshots.backup("hammer", "first", library)
        self.assertTrue(Path(receipt["folder"]).exists())
        fresh = self.root / "clean"
        with patch.multiple(wb, DATA=fresh, DB=fresh / "history.sqlite3"):
            self.assertGreater(snapshots.restore("hammer", "first", library)["restored"], 0)
            self.assertEqual(snapshots.restore("hammer", "first", library)["restored"], 0)
            self.assertFalse((fresh / "productions/florafauna").exists())
            plan = fresh / source.relative_to(self.root)
            plan.write_text("work in progress")
            with self.assertRaises(ValueError):
                snapshots.restore("hammer", "first", library)
            self.assertEqual(plan.read_text(), "work in progress")
        with self.assertRaises(ValueError):
            snapshots.allowed("marketing/hammer/../side.txt", "hammer")
        self.assertFalse(snapshots.allowed("marketing/hammer/first/script.ps1", "hammer"))

    def test_package_is_allowlisted(self):
        folder, recipe = self.plan("hammer")
        for name in prod.outputs(recipe):
            (folder / name).write_bytes(name.encode())
        recipe["approved"] = {n: lib.digest(folder / n) for n in prod.outputs(recipe)}
        result = prod.package(folder, recipe, recipe["approved"])
        with zipfile.ZipFile(result["zip"]) as z:
            self.assertEqual(z.namelist(), prod.outputs(recipe))
            self.assertNotIn("Outreach.csv", z.namelist())
        with self.assertRaises(FileExistsError):
            prod.package(folder, recipe, recipe["approved"])
        second = self.root / "second"
        second.mkdir()
        for name in prod.outputs(recipe):
            (second / name).write_bytes((folder / name).read_bytes())
        self.assertEqual(prod.package(second, recipe, recipe["approved"])["sha256"], result["sha256"])

    def test_bad_paths_wrong_mod_and_stale_sources(self):
        for name in ("..", "D:/test", "a/b", "a\\b", "CON.png", ".git", "hello:alternate"):
            with self.assertRaises(ValueError):
                lib.key(name)
        _, d = self.plan("frenchies")
        with self.assertRaises(ValueError):
            prod.validate(d, "florafauna")
        d["sources"]["extra.wav"] = "a" * 64
        with self.assertRaises(ValueError):
            prod.validate(d, "frenchies")

    def test_cues_join_only_across_adjacent_cuts(self):
        film = dict(cuts=[dict(frames=15, caption=c) for c in ("a", "a", None, "a", "title")])
        self.assertEqual(prod.timeline(film), ([["a", 0, 30], ["a", 45, 60], ["title", 60, 75]], 75))
        self.assertEqual(prod.stamp(75), "00:00:02,500")

    def test_capture_uses_existing_runner_and_requires_mute_evidence(self):
        with patch.object(showcase, "record") as recorder:
            marketing.marketing("capture", mod="hammer", scene="powers")
            recorder.assert_called_once_with(mod="hammer", scene="powers")
        log = self.root / "test.log"
        log.write_text("Minecraft playtest: mouse capture blocked, window hidden")
        with self.assertRaisesRegex(ValueError, "audio guard"):
            showcase.save_take(self.root, "hammer", "powers", "a"*40, [], log, origin="scripted")

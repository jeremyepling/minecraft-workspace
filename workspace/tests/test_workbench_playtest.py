from contextlib import closing, nullcontext
import gzip
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_playtest as pt
import workbench_site as site


class Playtest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        app = root / "ModrinthApp"
        self.profile = app / "profiles/1.21.1 NeoForge"
        self.saves = self.profile / "saves"
        (self.saves / "Personal").mkdir(parents=True)
        self.exe = root / "Modrinth App/Modrinth App.exe"
        self.exe.parent.mkdir()
        self.exe.touch()
        self.db = app / "app.db"
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("""
                CREATE TABLE instances (name,path,install_stage,applied_content_set_id,id);
                CREATE TABLE instance_content_sets (id,game_version,loader,loader_version);
                INSERT INTO instances VALUES ('Riverside','Riverside','installed',1,'other');
                INSERT INTO instances VALUES ('1.21.1 NeoForge','1.21.1 NeoForge','installed',1,'local:preview');
                INSERT INTO instance_content_sets VALUES (1,'1.21.1','neoforge','21.1.268');
            """)
        self.enterContext(patch.dict(os.environ, APPDATA=str(root), LOCALAPPDATA=str(root)))
        self.enterContext(patch.object(pt, "PROFILE", self.profile))
        self.enterContext(patch.multiple(pt.wb, DATA=root, DB=root / "events.db"))
        self.busy = self.enterContext(patch.object(pt.profile_activity, "busy", return_value=False))
        if os.name != "nt":
            self.enterContext(patch.object(pt.sync_jar, "profile_lock", return_value=nullcontext()))
        self.wait = self.enterContext(patch.object(pt, "wait_for_world"))
        self.launch = self.enterContext(patch.object(pt.actions.subprocess, "Popen"))
        self.enterContext(patch.object(pt.queue, "worktree", return_value=root))
        self.root = root
        self.rev = "a" * 40
        self.git = self.enterContext(patch.object(pt.ecosystem, "git",
                                    side_effect=lambda _, cmd, *args: self.rev if cmd == "rev-parse" else ""))
        self.feature = dict(mod="builders-workshop", branch="feature/example", stage="review", ask="Test the wall")
        with pt.wb.receipt_write() as con:
            pt.wb.append(con, "feature", pt.wb.now(), self.feature, key="event")
        name = "block_and_brush-1.21.1-neoforge-0.0.92.jar"
        self.jar = self.profile / "mods" / name
        self.jar.parent.mkdir()
        with ZipFile(self.jar, "w") as z:
            z.writestr("META-INF/neoforge.mods.toml", """
                [[mods]]
                modId="block_and_brush"
                version="0.0.92"
                [[dependencies.block_and_brush]]
                modId="minecraft"
                versionRange="[1.21.1]"
            """)
        artifact = root / "versions/1.21.1-neoforge/build/libs" / name
        artifact.parent.mkdir(parents=True)
        shutil.copyfile(self.jar, artifact)
        self.row = dict(mod=self.feature["mod"], branch=self.feature["branch"], feature="event",
                        revision=self.rev, digest=pt.sync_jar.digest(self.jar))
        recipe = pt.field_day.resolve(pt.GAME, pt.LOADER, ["block_and_brush"])
        recipe.update(loaderVersion="21.1.268", functions=["practice:kits"], checks={"block_and_brush": "tested"},
                      installedJars=[name], jarSha512={name: self.row["digest"]})
        self.archive = root / "new.zip"
        with ZipFile(self.archive, "w") as z:
            z.writestr("Field Day/world-recipe.json", json.dumps(recipe))
            z.writestr("Field Day/level.dat", gzip.compress(
                b"\x0a\0\0\x0a\0\x04Data\x0a\0\x07Version\x08\0\x04Name\0\x061.21.1\0\0\0"))

    def prepare(self):
        self.world = pt.handoff(self.row, self.archive)
        with pt.wb.database(readonly=True) as con:
            self.uri = "minecraft-workbench://playtest/" + pt.wb.playtest_reviews(con)["event"]["id"]

    def test_resume_and_exact_quick_play(self):
        self.prepare()
        old = self.uri
        (self.world / "progress").touch()
        self.prepare()
        with self.assertRaises(pt.Refused):
            pt.open_review(old)
        self.assertEqual(pt.open_review(self.uri, launch=False), self.world)
        self.launch.assert_not_called()

        def starting(world):
            with self.assertRaisesRegex(pt.Refused, "busy"):
                pt.open_review(self.uri)
            if os.name == "nt":
                with self.assertRaises(PermissionError):
                    self.jar.rename(self.jar.with_suffix(".queued"))
                replacement = self.jar.with_suffix(".replacement")
                replacement.touch()
                with self.assertRaises(PermissionError):
                    replacement.replace(self.jar)

        self.wait.side_effect = starting
        pt.open_review(self.uri)
        self.wait.assert_called_once_with(self.world)
        self.launch.assert_called_once_with([str(self.exe),
            "modrinth://launch/instance/local:preview?singleplayer_world=" + self.world.name], cwd=self.exe.parent)
        self.assertTrue((self.world / "progress").exists())
        self.assertEqual(set(self.saves.iterdir()), {self.world, self.saves / "Personal"})
        self.assertFalse((self.profile.parent / "Riverside").exists())

    def test_request_expires_on_change_even_if_worktree_stays(self):
        self.prepare()
        with pt.wb.receipt_write() as con:
            pt.wb.append(con, "feature", pt.wb.now(), dict(self.feature, stage="done"))
        with self.assertRaisesRegex(pt.Refused, "expired"):
            pt.open_review(self.uri)
        self.launch.assert_not_called()

    def test_preparation_takes_revision_and_digest_from_the_same_clean_receipt(self):
        spec = dict(mod=self.row["mod"], branch=self.row["branch"], revision=self.rev, dirty=None)
        job = dict(kind="parity", spec=spec, state="PASS",
                   artifacts={"1.21.1-neoforge": {"sha512": self.row["digest"]}})
        with patch.object(pt.queue, "lookup", return_value=job):
            self.assertEqual(pt.review("source"), dict(self.row, source="source"))
            self.rev = "c" * 40
            with self.assertRaises(pt.Refused):
                pt.handoff(pt.review("source"), self.archive)
            spec["dirty"] = "uncommitted"
            with self.assertRaises(pt.Refused):
                pt.review("source")
            spec["dirty"] = None
            job["state"] = "FAIL"
            with self.assertRaises(pt.Refused):
                pt.review("source")
        self.assertEqual(list(self.saves.iterdir()), [self.saves / "Personal"])

    def test_same_version_wrong_bytes_duplicate_busy_stale_revision_and_uri(self):
        self.prepare()
        for suffix in ("?profile=Riverside", "/../Personal", '" open', "#fragment"):
            with self.assertRaises(pt.Refused):
                pt.open_review(self.uri + suffix)
        self.busy.return_value = True
        with self.assertRaisesRegex(pt.Refused, "busy"):
            pt.open_review(self.uri)
        self.busy.return_value = False
        self.rev = "b" * 40
        with self.assertRaisesRegex(pt.Refused, "preview"):
            pt.open_review(self.uri)
        self.rev = self.row["revision"]
        duplicate = self.jar.with_name("another.jar")
        shutil.copyfile(self.jar, duplicate)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            pt.open_review(self.uri)
        duplicate.unlink()
        with ZipFile(self.jar, "a") as z:
            z.writestr("different", "bytes")
        with self.assertRaisesRegex(pt.Refused, "preview"):
            pt.open_review(self.uri)
        self.launch.assert_not_called()

    def test_different_build_has_a_separate_world(self):
        self.prepare()
        previous = self.world
        self.rev = "b" * 40
        spec = dict(mod=self.row["mod"], branch=self.row["branch"], revision=self.rev, dirty=None)
        job = dict(kind="parity", spec=spec, state="PASS",
                   artifacts={"1.21.1-neoforge": {"sha512": self.row["digest"]}})
        with patch.object(pt.queue, "lookup", return_value=job):
            self.row = pt.review("second")
        self.prepare()
        self.assertNotEqual(self.world, previous)
        self.assertTrue(previous.is_dir())

    def next_delivery(self):
        self.rev = "b" * 40
        artifact = self.root / self.jar.name
        shutil.copyfile(self.jar, artifact)
        with ZipFile(artifact, "a") as jar:
            jar.writestr("new-preview", "different bytes at the same mod version")
        checksum = pt.sync_jar.digest(artifact)
        cached = pt.queue.artifact_path(checksum)
        cached.parent.mkdir()
        shutil.copyfile(artifact, cached)
        source = "f" * 32
        spec = dict(mod=self.row["mod"], branch=self.row["branch"], revision=self.rev, dirty=None)
        with pt.wb.database() as db:
            detail = dict(kind="parity", spec=spec, artifacts={pt.TARGET: dict(name=self.jar.name, sha512=checksum)})
            db.execute("INSERT INTO queue VALUES (?, 'PASS', ?)", (source, json.dumps(detail)))
        self.enterContext(patch.object(pt, "register"))
        self.enterContext(patch.object(pt.wb, "catalog", return_value=({self.row["mod"]: {}}, {})))

        def dashboard():
            feature = dict(pt.tracked(self.row["mod"], self.row["branch"]), revision=self.rev)
            with pt.wb.database(readonly=True) as db:
                pt.wb.annotate_playtests([feature], db)
            page = self.root / "dashboard.html"
            page.write_text(json.dumps(feature), encoding="utf-8")
            return {"path": page}

        self.dashboard = self.enterContext(patch.object(pt.wb, "dashboard", side_effect=dashboard))
        archive = self.root / "updated.zip"
        with ZipFile(self.archive) as old, ZipFile(archive, "w") as new:
            for name in old.namelist():
                new.writestr(name, old.read(name).replace(self.row["digest"].encode(), checksum.encode()))
        return source, checksum, archive

    def test_delivery_replaces_same_version_and_verifies_the_final_review(self):
        self.prepare()
        (self.world / "progress").touch()
        source, checksum, archive = self.next_delivery()
        uri, world = pt.deliver(source, "Test the updated wall", archive=archive)
        self.assertEqual(pt.sync_jar.digest(self.jar), checksum)
        self.assertEqual(pt.open_review(uri, launch=False), world)
        self.assertNotEqual(world, self.world)
        self.assertTrue((self.world / "progress").exists())
        with self.assertRaisesRegex(pt.Refused, "expired"):
            pt.open_review(self.uri, launch=False)
        final = pt.tracked(self.row["mod"], self.row["branch"])
        self.assertEqual((final["ask"], final["tip"]), ("Test the updated wall", self.rev))
        self.launch.assert_not_called()

    def test_delivery_rejects_stale_archive_before_replacing_jar_or_review(self):
        self.prepare()
        source, _, _ = self.next_delivery()
        with self.assertRaisesRegex(pt.Refused, "Baseline mod JAR"):
            pt.deliver(source, "Test the updated wall", archive=self.archive)
        self.assertEqual(pt.sync_jar.digest(self.jar), self.row["digest"])
        self.assertEqual(pt.current(self.row["mod"], self.row["branch"]), "event")
        self.dashboard.assert_not_called()
        self.launch.assert_not_called()

    def test_delivery_requires_button_and_uses_protected_builder_for_installed_patch(self):
        source, checksum, archive = self.next_delivery()
        runtime = self.root / "standalone"
        args = runtime / pt.world_recipe.neoforge_args("21.1.268")
        args.parent.mkdir(parents=True)
        args.touch()

        def protected_build(command, *, check):
            self.assertTrue(check)
            self.assertEqual(Path(command[3]).name, "Build-WorkbenchPlaytestWorld.ps1")
            options = dict(zip(command[4::2], command[5::2]))
            self.assertEqual(options["-LoaderVersion"], "21.1.268")
            self.assertEqual(pt.sync_jar.digest(Path(options["-Jar"])), checksum)
            shutil.copyfile(archive, options["-Archive"])

        self.dashboard.side_effect = None
        page = self.root / "no-button.html"
        page.touch()
        self.dashboard.return_value = {"path": page}
        with patch.object(pt.subprocess, "run", side_effect=protected_build) as run:
            with self.assertRaisesRegex(pt.Refused, "button is missing"):
                pt.deliver(source, "Test the updated wall", runtime=runtime)
            run.assert_called_once()
        self.launch.assert_not_called()

    def test_mismatched_recipe_missing_app_and_wrong_saved_version(self):
        wrong = self.archive.with_name("old.zip")
        with ZipFile(self.archive) as original, ZipFile(wrong, "w") as archive:
            for name in original.namelist():
                archive.writestr(name, original.read(name).replace(self.row["digest"].encode(), b"0" * 128))
        with self.assertRaisesRegex(pt.Refused, "JAR"):
            pt.handoff(self.row, wrong)
        self.prepare()
        self.exe.unlink()
        with self.assertRaisesRegex(pt.Refused, "Install Modrinth"):
            pt.open_review(self.uri)
        self.exe.touch()
        level = self.world / "level.dat"
        level.write_bytes(gzip.compress(gzip.decompress(level.read_bytes()).replace(b"1.21.1", b"1.21.2")))
        with self.assertRaisesRegex(pt.Refused, "save"):
            pt.open_review(self.uri)
        self.launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows world lock")
    def test_in_use_save_refused_even_when_process_probe_misses_it(self):
        import msvcrt
        self.prepare()
        with (self.world / "session.lock").open("wb") as lock:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            with self.assertRaises(PermissionError):
                pt.open_review(self.uri)
        self.launch.assert_not_called()

    def test_no_recreation_or_overwriting_an_unmarked_save(self):
        self.prepare()
        (self.world / ".workbench").unlink()
        with self.assertRaises(pt.Refused):
            self.prepare()
        self.world.rename(self.saves / "Moved")
        with self.assertRaises(pt.Refused):
            pt.open_review(self.uri)
        self.assertFalse(self.world.exists())
        self.launch.assert_not_called()

    def test_wrong_loader_or_changed_instance(self):
        self.prepare()
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("UPDATE instances SET id='other' WHERE id='local:preview';")
        with self.assertRaises(pt.Refused):
            pt.open_review(self.uri)
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("UPDATE instance_content_sets SET loader_version='21.1.243';")
        with self.assertRaisesRegex(pt.Refused, "loader|neoforge"):
            self.prepare()
        self.launch.assert_not_called()

    def test_projection_never_includes_private_receipt_or_history(self):
        self.prepare()
        f = dict(self.feature, id="event", revision=self.rev)
        stale = dict(f, revision="b" * 40)
        with pt.wb.database(readonly=True) as con:
            pt.wb.annotate_playtests([f, stale], con)
        self.assertEqual(stale["playtest"], {"stale": True})
        f["playtest"].update(instance="private", archive="private", digest="private")
        data = site.project(dict(version=1, asOf="now", features=[f], decisions=[f], branches=[], releases=[]))
        self.assertEqual(data["features"][0]["playtest"],
                         dict(key=self.uri.split("/")[-1], barrel=0, loader="21.1.268"))
        self.assertNotIn("playtest", data["decisions"][0])
        self.assertNotIn("private", json.dumps(data))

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
import workbench_practice as pw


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
                CREATE TABLE instances (id PRIMARY KEY,path UNIQUE,applied_content_set_id,install_stage,
                    launcher_feature_version,update_channel DEFAULT 'release',name,icon_path,created,modified,
                    last_played,submitted_time_played,recent_time_played);
                CREATE TABLE instance_content_sets (id PRIMARY KEY,instance_id,name,source_kind,status,
                    game_version,protocol_version,loader,loader_version,created,modified);
                CREATE TABLE sync_feature_settings (feature TEXT PRIMARY KEY,globally_enabled,new_instance_default);
                INSERT INTO sync_feature_settings VALUES ('game_options',1,0),('creative_hotbars',0,1);
                CREATE TABLE instance_sync_preferences (
                    instance_id TEXT REFERENCES instances(id),feature TEXT REFERENCES sync_feature_settings(feature),
                    enabled INTEGER NOT NULL, PRIMARY KEY(instance_id,feature));
                CREATE TABLE instance_sync_checkpoints (instance_id TEXT,feature TEXT,variant TEXT,
                    PRIMARY KEY(instance_id,feature,variant),
                    FOREIGN KEY(instance_id,feature) REFERENCES instance_sync_preferences(instance_id,feature));
                INSERT INTO instances(id,path,applied_content_set_id,install_stage,launcher_feature_version,name)
                VALUES ('local:preview','1.21.1 NeoForge',1,'installed','migrated_launch_hooks','1.21.1 NeoForge'),
                ('other','Riverside',2,'installed','migrated_launch_hooks','Riverside Industrial Company');
                INSERT INTO instance_content_sets VALUES
                    (1,'local:preview','Default','local','available','1.21.1',767,'neoforge','21.1.268',0,0),
                    (2,'other','Default','local','available','1.21.1',767,'neoforge','21.1.268',0,0);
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
            z.writestr(recipe["name"] + "/world-recipe.json", json.dumps(recipe))
            z.writestr(recipe["name"] + "/datapacks/field-day/data/practice/function/starter.mcfunction", "starter")
            z.writestr(recipe["name"] + "/level.dat", gzip.compress(
                b"\x0a\0\0\x0a\0\x04Data\x03\0\x08GameType\0\0\0\x01\x0a\0\x07Version\x08\0\x04Name\0\x061.21.1\0\0\0"))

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
        spec = dict(mod=self.row["mod"], modId="block_and_brush", branch=self.row["branch"], revision=self.rev,
                    dirty=None, targets=[pt.TARGET], checkout=str(self.root), kind="parity")
        self.enterContext(patch.object(pt.queue, "assert_pinned"))
        with pt.wb.database() as db:
            detail = dict(kind="parity", mod=spec["mod"], spec=spec, artifacts={pt.TARGET: dict(name=self.jar.name, sha512=checksum)})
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

    def inbox(self, revision=None):
        f = dict(pt.tracked(self.row["mod"], self.row["branch"]), revision=revision or self.rev)
        with pt.wb.database(True) as con:
            pt.wb.annotate_playtests([f], con)
        board = pt.wb.planning.board([f], {})
        return f, board["needsYou"], board["readyToPlaytest"]

    def test_optional_mallet_preview_never_requests_input_and_failed_refresh_revokes_it(self):
        source, _, archive = self.next_delivery()
        key = self.row["mod"], self.row["branch"]
        active = pt.wb.track(*key, resolved=True, title="Mallet", tasks=["Verify Full"])
        goal = "Approve this build?"
        with patch.object(pw, "visit", side_effect=pt.Refused("no world")):
            with self.assertRaises(pt.Refused):
                pt.deliver(source, goal, exercise="studio", archive=archive)
        self.assertEqual(self.inbox()[1:], ([], []))
        with patch.object(pt.wb, "dashboard", side_effect=RuntimeError("failed refresh")):
            with self.assertRaises(RuntimeError):
                pt.deliver(source, goal, exercise="studio", archive=archive)
        self.assertEqual(self.inbox()[1:], ([], []))
        uri, _ = pt.deliver(source, goal, exercise="studio", archive=archive)
        f, needs, invites = self.inbox()
        self.assertEqual((f["id"], f["stage"], f["ask"]), (active["id"], "active", ""))
        self.assertEqual((needs, invites[0]["goal"], invites[0]["tasks"]), ([], goal, ["Verify Full"]))
        self.assertEqual(pt.wb.planning.board([f], {})["slots"], 1)
        self.assertEqual(self.inbox("d"*40)[1:], ([], []))
        projected = pt.wb.dashboard_feature(f)
        data = site.project(dict(version=1, asOf="now", features=[projected], decisions=[], branches=[], releases=[]))
        self.assertEqual((data["features"][0]["stage"], data["features"][0]["ask"]), ("playtest", goal))
        self.assertNotIn(uri.split("/")[-1], json.dumps(data))
        self.assertNotIn("playtestGoal", json.dumps(data))
        self.assertEqual(pt.wb.dashboard_feature(dict(f, playtestGoal=uri))["ask"], "[Local details omitted]")
        pt.wb.track(*key, resolved=True)
        self.assertEqual(self.inbox()[1:], ([], []))
        with self.assertRaises(pt.Refused):
            pt.open_review(uri, launch=False)
        pt.deliver(source, goal, exercise="studio", archive=archive, required=True)
        for revision in [self.rev, "c"*40]:
            f, needs, invites = self.inbox(revision)
            self.assertEqual((needs[0]["ask"], invites, f["tasks"]), (goal, [], ["Verify Full"]))
        pt.wb.track(*key, stage="done")
        self.assertEqual(self.inbox()[1:], ([], []))

    def test_legacy_early_handoff_and_superseded_preview_keep_history(self):
        source, _, archive = self.next_delivery()
        key = self.row["mod"], self.row["branch"]
        pt.wb.track(*key, resolved=True, tip=self.rev, tasks=["Verify Full"])
        with pt.wb.database() as con:
            prev = next(pt.wb.feature_history(con))
            spec = pt.queue.lookup(con, source)["spec"]
            pt.queue.insert(con, dict(spec, scope="Full"), after=source, build_pin="pinned")
            manual = dict(prev, stage="review", ask="Try the wall", inputIntent="required")
            for field in ("id", "stamp"):
                manual.pop(field)
            old = dict(manual)
            old.pop("inputIntent")
            pt.wb.append(con, "feature", pt.wb.now(), old, key="legacy")
            pt.wb.append(con, "playtest", pt.wb.now(), dict(self.row, feature="legacy", isolated=True,
                         revision=self.rev, source=source, digest=pt.queue.lookup(con, source)["artifacts"][pt.TARGET]["sha512"],
                         loader="21.1.268", barrel=None), key="a"*32)
        self.assertEqual(self.inbox()[2][0]["goal"], manual["ask"])
        self.assertEqual(self.inbox("c"*40)[1:], ([], []))
        with pt.wb.database(True) as con:
            self.assertEqual(next(pt.wb.rows(con, "feature"))["stage"], "review")
        pt.wb.track(*key, stage="done", note="Superseded Rectangle/Cube preview")
        self.assertEqual(self.inbox()[1:], ([], []))
        pt.wb.track(*key, stage="active", tasks=["Verify Full"], tip=self.rev)
        pt.wb.track(*key, stage="review", ask=manual["ask"])
        pt.deliver(source, manual["ask"], archive=archive)
        f, needs, invites = self.inbox()
        self.assertEqual((needs[0]["ask"], invites), (manual["ask"], []))

    def test_decision_survives_optional_handoff_and_withdrawal(self):
        source, _, archive = self.next_delivery()
        key = self.row["mod"], self.row["branch"]
        pt.wb.track(*key, stage="decision", ask="Which shape?", tasks=["Check costs"])
        pt.deliver(source, "Try the wall", archive=archive)
        f, needs, invites = self.inbox()
        self.assertTrue(f["playtest"]["key"])
        self.assertEqual((needs[0]["ask"], invites), ("Which shape?", []))
        pt.wb.track(*key, note="Withdraw link")
        f, needs, invites = self.inbox()
        self.assertNotIn("playtest", f)
        self.assertEqual((needs[0]["ask"], invites), ("Which shape?", []))

    def test_early_handoff_while_full_queued_and_failure_revokes_it(self):
        self.prepare()
        source, checksum, archive = self.next_delivery()
        with pt.wb.database() as con:
            quick = pt.queue.lookup(con, source)
            full = pt.queue.insert(con, dict(quick["spec"], scope="Full"), after=source)
        pt.wb.track(self.row["mod"], self.row["branch"], resolved=True, tasks=["Verify Full"])
        uri, world = pt.deliver(source, "Test the updated wall", archive=archive)
        self.assertEqual(len(self.inbox()[2]), 1)
        self.assertEqual(pt.open_review(uri, launch=False), world)
        self.assertEqual(pt.sync_jar.digest(world.parent.parent / "mods" / self.jar.name), checksum)
        self.assertEqual(pt.sync_jar.digest(self.jar), self.row["digest"])
        with pt.wb.database() as con:
            pt.queue.complete(con, pt.queue.lookup(con, full), "FAIL")
        self.assertEqual(self.inbox()[1:], ([], []))
        with self.assertRaises(pt.Refused):
            pt.open_review(uri, launch=False)
        self.launch.assert_not_called()

    def test_newer_direct_failure_blocks_early_handoff(self):
        self.prepare()
        source, _, archive = self.next_delivery()
        with pt.wb.database() as con:
            spec = pt.queue.lookup(con, source)["spec"]
            pt.wb.append(con, "parity", pt.wb.now(), spec, "direct")
            pt.wb.append(con, "finish", pt.wb.now(), dict(outcome="FAIL"), "end-direct")
        with self.assertRaises(pt.Refused):
            pt.deliver(source, "Try the updated wall", archive=archive)
        self.launch.assert_not_called()

    def test_delivery_isolates_same_version_and_verifies_the_final_review(self):
        self.prepare()
        (self.world / "progress").touch()
        source, checksum, archive = self.next_delivery()
        uri, world = pt.deliver(source, "Test the updated wall", archive=archive, required=True)
        self.assertEqual(pt.sync_jar.digest(self.jar), self.row["digest"])
        self.assertEqual(pt.sync_jar.digest(world.parent.parent / "mods" / self.jar.name), checksum)
        self.assertEqual(pt.open_review(uri, launch=False), world)
        self.assertNotEqual(world, self.world)
        self.assertTrue((self.world / "progress").exists())
        with self.assertRaisesRegex(pt.Refused, "expired"):
            pt.open_review(self.uri, launch=False)
        final = pt.tracked(self.row["mod"], self.row["branch"])
        self.assertEqual((final["ask"], final["tip"]), ("Test the updated wall", self.rev))
        self.launch.assert_not_called()

    def test_rename_preserves_instance_and_supports_isolated_feature_registration(self):
        import workbench_integration_preview as preview
        self.prepare()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO instance_sync_preferences VALUES ('local:preview','game_options',0)")
        original = pt.instance()
        preview.rename()
        preview.rename()
        self.assertEqual(pt.instance(), original)
        with self.assertRaisesRegex(pt.Refused, "expired"):
            pt.open_review(self.uri, launch=False)
        source, _, archive = self.next_delivery()
        uri, world = pt.deliver(source, "Test the wall", archive=archive)
        self.assertEqual(pt.open_review(uri, launch=False), world)
        with closing(sqlite3.connect(self.db)) as db:
            titles = dict(db.execute("SELECT path,name FROM instances"))
        self.assertEqual(titles[self.profile.name], "Integration Preview")
        folder = world.parent.parent.name
        self.assertTrue(titles[folder].startswith("Feature Playtest"))
        old_title = "Block & Brush Workshop · Review " + folder.split("-")[-1][:8]
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE instances SET name=? WHERE path=?", (old_title, folder))
        self.busy.side_effect = lambda profile: profile == world.parent.parent
        self.assertIn("busy", preview.migrate_titles(True))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT name FROM instances WHERE path=?", (folder,)).fetchone()[0], old_title)
        self.busy.side_effect = None
        self.assertIsNone(preview.migrate_titles(False))
        self.assertFalse((pt.wb.DATA / "integration-preview-rename.pending").exists())
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT name FROM instances WHERE path=?", (folder,)).fetchone()[0], titles[folder])
        self.assertEqual(pt.open_review(uri, launch=False), world)
        self.assertEqual(titles["Riverside"], "Riverside Industrial Company")

    def test_launch_checkpoint_and_repair_preserve_user_choices_and_world(self):
        source, _, archive = self.next_delivery()
        uri, world = pt.deliver(source, "Test the updated wall", archive=archive)
        key = pw.lookup(uri.split("/")[-1])["instance"]
        saved = world / "progress"
        saved.touch()
        checkpoint = "INSERT INTO instance_sync_checkpoints VALUES (?,'game_options','default')"

        def preferences(db):
            return sorted(db.execute("SELECT instance_id,feature,enabled FROM instance_sync_preferences"))

        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            self.assertEqual(preferences(db), [(key, "creative_hotbars", 1), (key, "game_options", 0)])
            db.execute(checkpoint, (key,))
            db.execute("DELETE FROM instance_sync_checkpoints")
            db.execute("UPDATE instance_sync_preferences SET enabled=0 WHERE feature='creative_hotbars'")
            db.execute("DELETE FROM instance_sync_preferences WHERE feature='game_options'")
            with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
                db.execute(checkpoint, (key,))

        with self.assertRaisesRegex(pt.Refused, "game options"):
            pt.open_review(uri, launch=False)
        self.assertEqual(pt.deliver(source, "Test the updated wall", archive=archive), (uri, world))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            self.assertEqual(preferences(db), [(key, "creative_hotbars", 0), (key, "game_options", 0)])
            db.execute(checkpoint, (key,))
        self.assertTrue(saved.exists())
        self.launch.assert_not_called()

    def test_unsupported_sync_schema_refuses_check_and_launch(self):
        source, _, archive = self.next_delivery()
        uri, _ = pt.deliver(source, "Try the wall", archive=archive)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TABLE instance_sync_preferences")
        for launch in (False, True):
            with self.assertRaisesRegex(pt.Refused, "Unsupported Modrinth"):
                pt.open_review(uri, launch=launch)
        self.launch.assert_not_called()

    def test_missing_options_default_rolls_back_registration(self):
        source, _, archive = self.next_delivery()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM sync_feature_settings WHERE feature='game_options'")
        with self.assertRaisesRegex(pt.Refused, "game options"):
            pt.deliver(source, "Try the wall", archive=archive)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM instances").fetchone(), (2,))
            self.assertEqual(db.execute("SELECT count(*) FROM instance_sync_preferences").fetchone(), (0,))
        self.assertEqual(list(self.profile.parent.glob("Workbench-*")), [])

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
            self.assertEqual(Path(command[4]).name, "Build-PracticeWorld.ps1")
            options = dict(zip(command[5::2], command[6::2]))
            self.assertEqual(options["-Version"], "21.1.268")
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

    def main_world(self):
        source, _, archive = self.next_delivery()
        with pt.wb.database() as db:
            job = pt.queue.lookup(db, source)
            job["spec"]["branch"] = "main"
            pt.queue.save(db, job, "PASS")
        with pt.wb.database(True) as db:
            main = pt.queue.lookup(db, source)
        row = pw.prepare(main, archive=archive)
        return row, archive, main

    def test_main_warm_launch_preserves_preview_classifies_same_version_and_rechecks_every_file(self):
        self.prepare()
        row, archive, main = self.main_world()
        link = pt.SCHEME + "://practice/" + row["id"]
        world = pt.open_review(link, launch=False)
        self.assertNotEqual(world.parent, self.saves)
        self.assertEqual(pt.sync_jar.digest(self.jar), self.row["digest"])
        (world / "saved-work").touch()
        self.assertEqual(pw.prepare(main, archive=archive)["id"], row["id"])
        self.assertTrue((world / "saved-work").exists())
        self.assertTrue((self.saves / "Personal").is_dir())
        with patch.object(pw.builds, "generator", return_value="changed"):
            with self.assertRaisesRegex(pt.Refused, "inputs changed"):
                pt.open_review(link)
        self.busy.return_value = True
        with self.assertRaisesRegex(pt.Refused, "busy"):
            pt.open_review(link)
        self.busy.return_value = False
        mods = world.parent.parent / "mods"
        extra = mods / "unexpected.jar"
        extra.touch()
        with self.assertRaises(pt.Refused):
            pt.open_review(link)
        extra.unlink()
        for suffix in ("?open=Personal", "/../Personal", "#1"):
            with self.assertRaises(pt.Refused):
                pt.open_review(link + suffix)
        shutil.copyfile(self.jar, mods / self.jar.name)
        with self.assertRaises(pt.Refused):
            pt.open_review(link)
        self.launch.assert_not_called()

    def test_same_jar_feature_main_independent_and_launch_does_not_prepare(self):
        row, archive, main = self.main_world()
        job = dict(main, id="e"*32, spec=dict(main["spec"], branch=self.row["branch"]))
        with pt.wb.database() as db:
            db.execute("INSERT INTO queue VALUES (?, 'PASS', ?)", (job["id"], json.dumps(job)))
        other, review = pt.deliver(job["id"], "Review the wall", archive=archive)
        with patch.object(pw, "prepare", side_effect=AssertionError("URI must be read-only")):
            self.assertEqual(pt.open_review(other, launch=False), review)
            world = pt.open_review(pt.SCHEME + "://practice/" + row["id"], launch=False)
            self.assertNotEqual(world.parent.parent, review.parent.parent)
            self.assertEqual(pt.sync_jar.digest(self.jar), self.row["digest"])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE instance_content_sets SET instance_id='wrong' WHERE instance_id=?", (row["instance"],))
        with self.assertRaises(pt.Refused):
            pw.visit(row)
        self.assertEqual(pt.open_review(other, launch=False), review)

    def test_scheduled_busy_and_unchanged_reviews_preserve_links_without_executing_an_adapter(self):
        row, archive, main = self.main_world()
        job = dict(main, id="e"*32, spec=dict(main["spec"], branch=self.row["branch"]))
        with pt.wb.database() as db:
            db.execute("INSERT INTO queue VALUES (?, 'PASS', ?)", (job["id"], json.dumps(job)))
        link, review = pt.deliver(job["id"], "Review the wall", archive=archive)
        launch = pt.SCHEME + "://practice/" + row["id"]
        main_save = pt.open_review(launch, launch=False)
        self.enterContext(patch.object(pw, "matrix", return_value={}))
        self.enterContext(patch.object(pw, "upkeep", side_effect=pt.Refused(pt.BUSY)))
        guard = self.enterContext(patch.object(pw.builds, "trusted_adapter", side_effect=pt.Refused("changed")))
        pw.status(row["mod"], "Ready", targets={pt.TARGET: "Ready"})
        self.busy.return_value = True
        pw.catch_up([row["mod"]], scheduled=True)
        self.busy.return_value = False
        with pt.wb.database(True) as db:
            state = pw.latest(db, "practice-status")[row["mod"]]
            self.assertEqual((state["state"], state["targets"]), ("Deferred", {pt.TARGET: "Ready"}))
        self.assertEqual(pt.open_review(launch, launch=False), main_save)
        self.assertEqual(pt.open_review(link, launch=False), review)
        pw.catch_up([row["mod"]], scheduled=True)
        guard.assert_not_called()
        self.assertEqual(pt.open_review(link, launch=False), review)
        pw.status(row["mod"], "Blocked")
        with patch.object(pw.builds, "generator", return_value="changed"):
            pw.catch_up([row["mod"]], scheduled=True)
        guard.assert_called_once()
        for uri in (launch, link):
            with self.assertRaises(pt.Refused):
                pt.open_review(uri, launch=False)
        self.launch.assert_not_called()

    def test_new_attempt_and_blocked_receipts_expire_copied_links(self):
        source, _, archive = self.next_delivery()
        link, world = pt.deliver(source, "Try the wall", archive=archive)
        with pt.wb.receipt_write() as db:
            pt.wb.append(db, "practice-review-blocked", pt.wb.now(), dict(review=link.split("/")[-1]))
        with self.assertRaises(pt.Refused):
            pt.open_review(link, launch=False)
        new_link, revisited = pt.deliver(source, "Try the wall", archive=archive)
        self.assertNotEqual(new_link, link)
        self.assertEqual(world, revisited)
        with pt.wb.database() as db:
            db.execute("INSERT INTO queue SELECT ?,state,detail FROM queue WHERE id=?", ("d"*32, source))
        with self.assertRaises(pt.Refused):
            pt.open_review(new_link, launch=False)
        current, revisited = pt.deliver("d"*32, "Try the wall", archive=archive)
        self.assertEqual(revisited, world)
        self.assertNotEqual(current, new_link)

    def test_manual_report_cannot_follow_same_revision_world_replacement(self):
        row, _, _ = self.main_world()
        argv = ["practice", "record", row["mod"], "studio", "pass",
                "--revision", self.rev, "--note", "Observed", "--world", "stale"]
        with patch.object(sys, "argv", argv), self.assertRaises(pt.Refused):
            pw.main()
        with pt.wb.database(True) as con:
            self.assertFalse(list(pt.wb.rows(con, "practice-manual")))

    def test_pack_control_never_adopts_a_personal_world_or_runs_exporter(self):
        from practice_riverside import visit, NAME
        row = dict(mod="riverside", identity="a"*64, revision=self.rev, instance="other", loader="21.1.268",
                   stations=["Foundry"], name=NAME, branch="main", pack=True)
        pack = self.profile.parent / "Riverside"
        (pack / "mods").mkdir(parents=True)
        (pack / "saves/Personal").mkdir(parents=True)
        target = pack / "saves" / ("Workbench-riverside-" + "a"*12)
        raw = dict(schema=1, mod="riverside", name=NAME, packSha256=row["identity"], stations=row["stations"],
                   game=pt.GAME, loader="neoforge-21.1.268")
        pin = {k:v for k,v in row.items() if k != "stations"}
        with patch.object(pw.riverside, "pinned", return_value=(self.root, pack, {}, pin)), \
                patch.object(pt.subprocess, "run", side_effect=AssertionError("unexpected exporter")):
            with self.assertRaises(pt.Refused):
                visit(row)
            target.mkdir()
            with ZipFile(self.archive) as source:
                (target / "level.dat").write_bytes(source.read(next(n for n in source.namelist() if n.endswith("level.dat"))))
            marker = target / "workbench-practice.json"
            for override in (dict(path="../Personal"), dict(packSha256="a"*12+"b"*52), dict(game="26.3")):
                marker.write_text(json.dumps(dict(raw, **override)))
                with self.assertRaises(pt.Refused):
                    visit(row)
            marker.write_text(json.dumps(raw))
            self.assertEqual(visit(row), target)
            (pack / "mods/extra.jar").touch()
            with self.assertRaisesRegex(pt.Refused, "Riverside.*refresh Practice Worlds.*Unexpected extra.jar"):
                visit(row)
            with patch.object(pw.riverside, "pinned", return_value=(self.root, pack, {"pinned.jar": "a"*64}, pin)):
                with self.assertRaisesRegex(pt.Refused, "Riverside.*Expected pinned.jar.*Unexpected extra.jar"):
                    visit(row)
            with patch.object(pw.riverside, "pinned", return_value=(self.root, pack, {"extra.jar": "a"*64}, pin)):
                with self.assertRaisesRegex(pt.Refused, "Riverside.*File contents changed for extra.jar"):
                    visit(row)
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
            db.executescript("UPDATE instances SET id='changed' WHERE id='local:preview';")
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
        self.assertNotIn("playtest", data["features"][0])
        self.assertNotIn("playtest", data["decisions"][0])
        self.assertNotIn("private", json.dumps(data))

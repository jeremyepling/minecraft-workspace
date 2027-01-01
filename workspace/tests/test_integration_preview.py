from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_integration_preview as preview

jars = preview.jars


class IntegrationPreview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.root / "profiles/1.21.1 NeoForge"
        self.mods = self.path / "mods"
        self.mods.mkdir(parents=True)
        self.receipts = self.path / ".playtest-builds"
        self.receipts.mkdir()
        self.enterContext(patch.object(preview.pt, "PROFILE", self.path))
        self.enterContext(patch.object(jars, "PREVIEW_PATH", self.path))
        self.enterContext(patch.multiple(preview.wb, DATA=self.root, DB=self.root / "db"))
        if os.name != "nt":
            self.enterContext(patch.object(jars, "profile_lock", return_value=nullcontext()))
        self.idle = self.enterContext(patch.object(preview, "idle", return_value=("key", "Integration Preview", "21.1.268")))
        self.old = self.jar(self.mods / "hammer-1.21.1-neoforge-1.jar")
        self.before = self.old.read_bytes()
        self.other = self.jar(self.mods / "cloth-config.jar", "cloth_config")
        self.saved = self.other.read_bytes()
        self.source = self.jar(self.root / "archive.jar", extra="new build")
        self.build = preview.Build("hammer", "a"*40, "b"*32, self.source, self.old.name, jars.digest(self.source))

    def jar(self, path, mod="hammer", game="1.21.1", extra=""):
        with ZipFile(path, "w") as z:
            z.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="{mod}"\nversion="1"\n'
                       f'[[dependencies.{mod}]]\nmodId="minecraft"\nversionRange="[{game}]"')
            z.writestr("payload", extra)
        return path

    def test_same_version_dry_repeat_and_stale_worker(self):
        pending = self.receipts / "hammer.pending.jar"
        pending.write_bytes(self.before)
        with patch.object(preview, "candidate", return_value=self.build):
            self.assertEqual(preview.reconcile("hammer")["result"], "would update")
            self.assertEqual(self.old.read_bytes(), self.before)
            self.assertEqual(preview.reconcile("hammer", apply=True)["result"], "updated")
            self.assertEqual(preview.reconcile("hammer", apply=True)["result"], "current")
        self.assertFalse(pending.exists())
        self.assertEqual(self.old.read_bytes(), self.source.read_bytes())
        self.assertEqual(self.other.read_bytes(), self.saved)
        backup, = self.receipts.glob("backup-hammer-*/*.jar")
        self.assertEqual(backup.read_bytes(), self.before)
        self.assertEqual((self.receipts / "hammer.sha512").read_text(), self.build.digest)

    def test_concurrent_writers_serialize(self):
        if os.name != "nt":
            with preview.queue.exclusive(self.root / "lock") as first, preview.queue.exclusive(self.root / "lock") as second:
                self.assertTrue(first)
                self.assertFalse(second)
            return
        with patch.object(preview, "candidate", return_value=self.build), ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(lambda _: preview.reconcile("hammer", apply=True)["result"], range(2)))
        self.assertCountEqual(outcomes, ["updated", "current"])
        self.assertEqual(jars.digest(self.old), self.build.digest)

    def test_busy_or_superseded_at_commit_then_retry(self):
        with patch.object(preview, "candidate", return_value=self.build) as read:
            self.idle.side_effect = [None, preview.pt.Refused("busy")]
            with self.assertRaisesRegex(ValueError, "busy"):
                preview.reconcile("hammer", apply=True)
            self.idle.side_effect = None
            read.side_effect = [self.build, self.build, replace(self.build, revision="c"*40)]
            with self.assertRaisesRegex(ValueError, "superseded"):
                preview.reconcile("hammer", apply=True)
            self.assertEqual(self.before, self.old.read_bytes())
            read.side_effect = None
            self.assertEqual(preview.reconcile("hammer", apply=True)["result"], "updated")

    def test_locked_jar_gets_no_detached_worker_and_next_run_reselects(self):
        with patch.object(preview, "candidate", return_value=self.build) as selected:
            with patch.object(jars, "install", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    preview.reconcile("hammer", apply=True)
            self.assertEqual(self.old.read_bytes(), self.before)
            self.assertFalse(list(self.receipts.glob("*.pending.*")))
            self.jar(self.source, extra="superseding build")
            selected.return_value = replace(self.build, digest=jars.digest(self.source))
            self.assertEqual(preview.reconcile("hammer", apply=True)["result"], "updated")
            self.assertEqual(self.old.read_bytes(), self.source.read_bytes())

    def test_dirty_changed_branch_and_unpublished_checkout_refused(self):
        project = preview.PROJECTS["hammer"]
        root = self.root / project["checkout"]
        root.mkdir(parents=True)
        origin = f"https://github.com/{project['repository']}.git".encode()
        oid = b"a"*40
        status = b"# branch.oid " + oid + b"\n# branch.head main"
        with patch.object(preview.wb, "HOME", self.root / "workspace"), \
                patch.object(preview.subprocess, "check_output") as git:
            for bad in (status + b"\n? dirty", status.replace(b"main", b"feature/x"),
                        status.replace(oid, b"b"*40)):
                git.side_effect = [oid, origin, bad]
                with self.assertRaisesRegex(ValueError, "clean published"):
                    preview.head(project)
            git.side_effect = [oid, origin, status]
            self.assertEqual(preview.head(project), (root, oid.decode()))

    def test_wrong_id_target_loader_and_hash(self):
        for mod, game in (("other", "1.21.1"), ("hammer", "26.3"), ("hammer", "1.21.1")):
            self.jar(self.source, mod, game)
            if game == "1.21.1" and mod == "hammer":
                with ZipFile(self.source, "a") as z:
                    z.writestr("fabric.mod.json", "{}")
            with self.assertRaises(ValueError):
                preview.update("hammer", replace(self.build, digest=jars.digest(self.source)), apply=True)
        with self.assertRaisesRegex(ValueError, "changed"):
            preview.update("hammer", self.build, apply=True)
        self.assertEqual(self.before, self.old.read_bytes())

    def test_ambiguous_disabled_missing_and_marker_failure(self):
        for name in ("duplicate.jar", "duplicate.jar.disabled"):
            self.jar(self.mods / name)
            with self.assertRaises(ValueError):
                preview.update("hammer", self.build, apply=True)
            (self.mods / name).unlink()
        with patch.object(preview, "candidate", return_value=self.build), patch.object(jars, "write_marker", side_effect=OSError):
            with self.assertRaises(OSError):
                preview.update("hammer", self.build, apply=True)
        self.assertEqual(self.before, self.old.read_bytes())
        self.old.unlink()
        with self.assertRaises(ValueError):
            preview.update("hammer", self.build, apply=True)

    def test_legacy_wands_needs_archive_and_pending_wins(self):
        project = preview.PROJECTS["wands"]
        spec = dict(mod="wands", branch="playtest", revision="rev", targets=preview.projects.CHECKS["wands"])
        job = dict(mod="wands", kind="project", spec=spec, state="PASS")
        with patch.object(preview.wb, "database", return_value=nullcontext()), \
                patch.object(preview.wb, "queue_rows", return_value=[job]) as rows:
            self.assertIsNone(preview.latest(project, "rev"))
            rows.return_value = [dict(job, artifacts={}), dict(job, state="RUNNING")]
            self.assertEqual(preview.latest(project, "rev")["state"], "RUNNING")
        root = self.root / "versions" / preview.TARGET / "build/libs"
        root.mkdir(parents=True)
        release = self.jar(root / "BuildingWands_1_release_neoforge_1.21.1.jar", "wands")
        self.jar(root / "BuildingWands_1_release_neoforge_1.21.1-slim.jar", "wands")
        item = preview.queue.wands_artifact(dict(checkout=str(self.root)))[preview.TARGET]
        self.assertEqual(item["name"], release.name)
        self.assertEqual(jars.digest(preview.queue.artifact_path(item["sha512"])), jars.digest(release))

    def test_legacy_pending_direct_and_feature_cannot_authorize_install(self):
        with self.assertRaises(ValueError):
            jars.finish_pending(self.path, "hammer", "neoforge", self.old)
        self.assertFalse(jars.is_preview(self.root / "unrelated" / self.path.name))
        with self.assertRaises(ValueError):
            jars.sync("neoforge", self.source, self.path, required_id="hammer")
        run = dict(mod="hammer", revision="rev", branch="feature/foo", id="test", dirty=False,
                   local=False, scope="Iterate", targets=[preview.TARGET], counts={preview.TARGET: 1},
                   stamp="now", outcome="PASS", checkout=str(preview.wb.HOME.parent / "hammer/main"))
        with patch.object(preview.wb, "database", return_value=nullcontext()), \
                patch.object(preview.wb, "parity_data", return_value=dict(queue=[], jobs=[run])):
            self.assertIsNone(preview.latest(preview.PROJECTS["hammer"], "rev"))
            run["branch"] = "main"
            self.assertIsNone(preview.latest(preview.PROJECTS["hammer"], "rev"))
            run["outcome"] = "FAIL"
            self.assertEqual(preview.latest(preview.PROJECTS["hammer"], "rev")["state"], "FAIL")
        self.assertEqual(self.before, self.old.read_bytes())

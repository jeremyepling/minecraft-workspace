import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_disk as disk
import workbench_mcp as mcp


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {k:v for k,v in os.environ.items()
                                                   if not k.startswith("GIT_")}, clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.home = self.root / "workspace"
        self.home.mkdir()
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=self.home / ".workbench"))
        self.main = self.root / "hammer/main"
        self.main.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.main)], check=True)
        self.folder = self.root / "hammer/archive/example"
        self.folder.mkdir(parents=True)
        self.old = time.time() - 30 * disk.DAY
        self.marker = self.put(disk.POINTER, "gitdir: " + str(self.main / ".git/worktrees/example"))
        self.jar = self.put(".gradle/loom-cache/abc/mc.jar")

    def put(self, rel, data="old"):
        f = self.folder / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data, encoding="utf-8")
        os.utime(f, (self.old, self.old))
        os.utime(self.folder, (self.old, self.old))
        return f

    def test_preview_apply_and_repeat(self):
        generated = [self.jar, self.put("versions/1.21.1-fabric/build/classes/java/main/A.class"),
                     self.put("versions/26.3-neoforge/build/moddev/game.jar"),
                     self.put("build/libs/hammer-26.3-fabric-0.0.7.jar"),
                     self.put(".gradle/loom-cache/mc.jar.backup"), self.put(".gradle-build-cache/"+"1"*32)]
        protected = [self.put(p) for p in (
            "src/main/Actual.java", "build/libs/custom.jar", "build/libs/release/hammer-26.3-fabric-0.0.7.jar",
            "versions/26.3-fabric/build/test-results/test/results.xml", "run/saves/mine/level.dat",
            ".tmp/brush-studio/screenshot.png", ".gradle/gradle.properties", "build/reports/tests/receipt",
            "versions/other/build/classes/Test.class", ".gradle/loom-cache/notes.md", "build/moddev/saves/test.jar",
            "build/classes/data/level.dat", "build/classes/data/private.class", "build/classes/bin/.git",
            "build/classes/bin/protected.class", "build/dev-mods/other.log")]
        self.assertEqual(disk.run()["eligibleBytes"], 3*len(generated))
        self.assertIsNone(disk.latest())
        self.assertTrue(all(f.is_file() for f in generated))
        result = disk.run(apply=True)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["removedBytes"], 3*len(generated))
        self.assertEqual(result["removedFiles"], len(generated))
        self.assertTrue(all(not f.exists() for f in generated))
        self.assertTrue(all(f.is_file() for f in protected+[self.marker]))
        self.assertEqual(disk.run()["eligibleBytes"], 0)
        self.assertEqual(mcp.call("minecraft_disk", {}), result)
        with self.assertRaises(ValueError):
            mcp.call("minecraft_disk", {"apply": True})

    def test_retirement_and_file_clocks(self):
        recent = self.put("build/classes/B.class")
        fresh_package = self.put("build/libs/hammer-26.3-fabric-0.0.7.jar")
        os.utime(recent)
        os.utime(self.folder)
        self.assertEqual(disk.run(apply=True)["removedFiles"], 0)
        week = time.time() - 7 * disk.DAY
        os.utime(self.folder, (week, week))
        self.assertEqual(disk.run(apply=True)["removedFiles"], 1)
        self.assertTrue(recent.exists() and fresh_package.exists())

    def test_registration_pin_and_invalid_pointer(self):
        for path in (self.folder, self.folder / "nested"):
            with patch.object(disk, "worktrees", return_value=[self.main, path]):
                self.assertEqual(disk.run(apply=True)["removedFiles"], 0)
        for name in (".git", disk.PIN):
            protected = self.put(name)
            self.assertEqual(disk.run(apply=True)["removedFiles"], 0)
            protected.unlink()
        for text in ("", "gitdir: /other/main/.git/worktrees/example", "invalid"):
            self.put(disk.POINTER, text)
            self.assertEqual(disk.run(apply=True)["removedFiles"], 0)
        self.marker.unlink()
        os.utime(self.folder, (self.old, self.old))
        self.assertEqual(disk.run(apply=True)["removedFiles"], 0)
        self.assertTrue(self.jar.exists())

    def test_symlinks_and_nested_worktree(self):
        target = self.main / "output"
        target.mkdir()
        external = target / "mine.jar"
        external.write_bytes(b"mine")
        self.put("versions/26.3-fabric/.git")
        nested = self.put("versions/26.3-fabric/build/moddev/mine.jar")
        try:
            (self.folder / ".gradle/loom-cache/link").symlink_to(target, target_is_directory=True)
            (self.folder / ".gradle/loom-cache/linked.jar").symlink_to(external)
        except OSError:
            if os.name != "nt":
                raise
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            "New-Item -ItemType Junction -Path link -Target $env:TEST_TARGET | Out-Null"],
                           cwd=self.folder / ".gradle/loom-cache", check=True, env=dict(os.environ, TEST_TARGET=str(target)))
        result = disk.run(apply=True)
        self.assertEqual(result["removedFiles"], 1)
        self.assertTrue(external.exists() and nested.exists())

    def test_rechecks_and_weekly_lease(self):
        info = self.jar.lstat()
        self.jar.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            disk.remove(self.jar, info, self.folder)
        with self.assertRaises(ValueError):
            disk.remove(self.jar, self.jar.lstat(), self.main)
        self.assertEqual(disk.run(due=True)["removedFiles"], 0)
        new = self.put("build/classes/C.class")
        self.assertIn("skipped", disk.run(due=True))
        with patch.object(disk.time, "time", return_value=time.time()+8*disk.DAY):
            self.assertEqual(disk.run(due=True)["removedFiles"], 2)
        self.assertFalse(new.exists())
        with disk.exclusive(wb.DATA / "disk-cleanup.lock") as held:
            self.assertTrue(held)
            self.assertIn("skipped", disk.run(apply=True))

    def test_stale_report_is_never_a_deletion_plan(self):
        wb.DATA.mkdir()
        (wb.DATA / "disk-cleanup.json").write_text(json.dumps({"delete": str(self.main)}))
        with patch.object(disk, "worktrees", side_effect=ValueError("No main")):
            self.assertTrue(disk.run(due=True)["errors"])
        self.assertTrue(self.jar.exists() and self.main.is_dir())

    def test_due_keeps_pack_versions_inside_generated_outputs(self):
        kept = []
        for version, marker in (("v1", "MODS/provider.jar"), ("v2", "manifest.json"),
                                ("v3", "modrinth.index.json"), ("v4", "server.properties"),
                                ("v5", "client.ZIP"), ("v6", "client.mrpack")):
            base = f"build/moddev/{version}/"
            kept.extend((self.put(base + marker), self.put(base + "libraries/a.jar"),
                         self.put(base + "server.jar")))
        kept.append(self.put("versions/26.3-fabric/build/kubejs/startup_scripts/a.js"))
        kept.append(self.put("versions/26.3-fabric/build/dev-mods/companion.jar"))
        self.assertEqual(disk.run()["eligibleBytes"], self.jar.stat().st_size)
        self.assertEqual(disk.run(due=True)["removedFiles"], 1)
        self.assertFalse(self.jar.exists())
        self.assertTrue(all(p.read_bytes() == b"old" for p in kept))

    def test_pack_at_retired_root_blocks_cleanup(self):
        self.put("defaultconfigs/config.toml")
        self.assertEqual(disk.run(apply=True)["removedFiles"], 0)
        self.assertTrue(self.jar.is_file())

    def test_review_is_advisory_and_does_not_delay_cleanup(self):
        scratch = self.home / ".tmp/pack"
        scratch.mkdir(parents=True)
        checkout = self.main.parent / "worktrees/feature"
        checkout.mkdir(parents=True)
        with patch.object(disk, "worktrees", return_value=[self.main, checkout]), \
             patch.object(disk, "measure", return_value=(1024**3, self.old)):
            result = disk.run(inventory=True)
        self.assertEqual({i["path"] for i in result["items"]},
                         {"workspace/.tmp/pack", "hammer/worktrees/feature"})
        self.assertIn("Keep all test pack versions", next(i["reason"] for i in result["items"] if not i["mod"]))
        self.assertIsNone(disk.latest())
        self.assertEqual(disk.latest("disk-review"), result)
        self.assertTrue(self.jar.is_file())
        self.assertEqual(disk.run(due=True)["removedFiles"], 1)
        self.assertTrue(scratch.is_dir() and checkout.is_dir())

    def test_mixed_folders_remain_protected(self):
        docs = self.put("build/notes.txt")
        self.put("build/.git")
        cache = self.put("build/moddev/anything.jar")
        with patch.object(disk, "worktrees", return_value=[self.main]):
            result = disk.run(apply=True)
        self.assertEqual(result["removedFiles"], 1)
        self.assertTrue(cache.is_file() and docs.is_file())

    def test_paused_automatic_sweep_keeps_files(self):
        wb.DATA.mkdir()
        (wb.DATA / "pause-disk-cleanup").touch()
        self.assertIn("skipped", disk.run(due=True))
        self.assertTrue(self.jar.is_file())
        self.assertIsNone(disk.latest())

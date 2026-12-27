import gzip
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_runtime as rt


class RuntimeLibrary(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.data = self.home / ".workbench"
        self.store = self.data / "runtime-library"
        self.enterContext(patch.multiple(rt.wb, HOME=self.home, DATA=self.data))
        self.roots = [self.data / "restarts" / str(i) / "server" for i in range(4)]
        self.rows = []
        self.jars = []
        for root in self.roots:
            (root / "libraries").mkdir(parents=True)
            self.jars.append(self.record(root / "server.jar"))
        self.jar = self.jars[0]
        self.key = self.rows[0]["sha256"]
        self.primary = self.store / (self.key + ".jar")
        self.backup = self.store / (self.key + ".backup")
        self.folder = self.roots[0].relative_to(self.home).as_posix()
        self.addCleanup(self.unprotect)

    def unprotect(self):
        for p in self.home.rglob("*"):
            if p.is_file() and not p.is_symlink():
                p.chmod(stat.S_IWRITE)

    def record(self, path, content=b"same"):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(content)
        s = path.stat()
        self.rows.append(dict(path="workspace/" + path.relative_to(self.home).as_posix(), category="runtime",
                              fileId=str(s.st_ino), volume=str(s.st_dev), modifiedNs=str(s.st_mtime_ns),
                              bytes=s.st_size, allocated=4096, links=1, sha256=rt.digest(path)))
        return path

    def command(self, op="apply"):
        path = self.home / "audit.gz"
        if not path.exists():
            path.write_bytes(gzip.compress(b"\n".join(json.dumps(r).encode() for r in self.rows)))
        return rt.run(op, path, rt.digest(path))

    def test_preview_apply_verify_restore(self):
        self.assertEqual(self.command("preview")["eligibleBytes"], 8192)
        self.assertFalse(self.store.exists())
        self.assertEqual(self.command()["linked"], 4)
        self.assertTrue(all(p.samefile(self.primary) for p in self.jars))
        self.assertFalse(self.backup.samefile(self.primary))
        self.assertEqual(self.backup.read_bytes(), b"same")
        self.assertFalse(self.jar.stat().st_mode & stat.S_IWRITE)
        self.assertEqual(rt.run("verify")["shared"], 4)
        self.assertEqual(self.command()["linked"], 0)
        self.assertEqual(rt.run("restore", folder=self.folder)["restored"], 1)
        self.assertEqual(self.jar.read_bytes(), b"same")
        self.assertEqual(self.jar.stat().st_nlink, 1)
        self.assertEqual(rt.run("verify")["private"], 1)
        self.jar.write_bytes(b"edited")
        self.assertEqual(self.jars[1].read_bytes(), b"same")
        self.assertFalse(self.primary.stat().st_mode & stat.S_IWRITE)
        with self.assertRaises(ValueError):
            rt.run("verify")

    def test_refuse_changed_input_before_replacing(self):
        self.jars[-1].write_bytes(b"nope")
        with self.assertRaises(ValueError):
            self.command()
        self.assertTrue(all(p.stat().st_nlink == 1 for p in self.jars))
        self.assertFalse(self.primary.exists())

    def test_ignore_unreviewed_areas_mods_and_unique_builds(self):
        keep = []
        for i, root in enumerate(self.roots):
            keep.append(self.record(root / "mods/hammer.jar"))
            keep.append(self.record(self.home / f".tmp/pack{i}/libraries/net/thing/x.jar"))
            keep.append(self.record(root / "libraries/net/example/unique.jar", bytes([i])))
            keep.append(self.record(root / "saves/world/server.jar"))
        self.assertEqual(self.command()["linked"], 4)
        self.assertTrue(all(p.stat().st_nlink == 1 for p in keep))
        self.assertIsNone(rt.location("claim-gameplay/runs/../server.jar"))
        self.assertIsNone(rt.location("claim-gameplay/runs/x/server.jar:ads.jar"))

    def test_fail_closed_on_protected_roots_and_relinked_files(self):
        for name in ("manifest.json", ".workbench-keep", "kubejs", "original.zip"):
            marker = self.roots[0] / name
            marker.touch()
            with self.assertRaises(ValueError):
                self.command()
            marker.unlink()
        os.link(self.jar, self.home / "external.jar")
        with self.assertRaises(ValueError):
            self.command()
        self.assertFalse(self.primary.exists())

    def test_corruption_cannot_propagate_through_restore(self):
        self.command()
        self.backup.chmod(stat.S_IWRITE)
        self.backup.write_bytes(b"bad")
        self.backup.chmod(stat.S_IREAD)
        with self.assertRaises(ValueError):
            rt.run("restore", folder=self.folder)
        self.assertTrue(self.jar.samefile(self.primary))
        self.assertEqual(self.jar.read_bytes(), b"same")

    def test_recover_from_bad_primary_using_independent_copy(self):
        self.command()
        self.primary.chmod(stat.S_IWRITE)
        self.primary.write_bytes(b"bad")
        self.primary.chmod(stat.S_IREAD)
        with self.assertRaises(ValueError):
            rt.run("verify")
        rt.run("restore", folder=self.folder)
        self.assertEqual(self.jar.read_bytes(), b"same")
        self.assertFalse(self.jar.samefile(self.backup))

    @unittest.skipUnless(os.name == "nt", "Windows cache metadata")
    def test_server_cache_metadata_partitions_identical_jars_and_restores(self):
        values = {":ETag:$DATA": b"etag", ":LoomHash:$DATA": b"cache"}
        for path, row in zip(self.jars[:3], self.rows):
            for name, data in values.items():
                Path(str(path) + name).write_bytes(data)
            row["streams"] = {k: hashlib.sha256(v).hexdigest() for k, v in values.items()}
            row["modifiedNs"] = str(path.stat().st_mtime_ns)
        self.assertEqual(self.command()["linked"], 3)
        self.assertFalse(self.jar.samefile(self.jars[-1]))
        self.assertEqual(rt.streams(self.jars[-1]), {})
        self.assertEqual(rt.streams(self.jar), values)
        self.assertEqual(rt.run("verify")["shared"], 3)
        rt.run("restore", folder=self.folder)
        self.assertEqual(rt.streams(self.jar), values)

    @unittest.skipUnless(os.name == "nt", "Windows cache metadata")
    def test_unknown_stream_preserved_and_blocks_replacement(self):
        extra = Path(str(self.jars[-1]) + ":private")
        extra.write_bytes(b"private")
        with self.assertRaises(ValueError):
            self.command()
        self.assertEqual(extra.read_bytes(), b"private")
        self.assertEqual(self.jar.stat().st_nlink, 1)

    def test_resume_interrupted_group(self):
        original = rt.stage_link
        def interrupt(source, dest, info):
            if dest == self.jars[1]:
                raise OSError("interrupted")
            original(source, dest, info)
        with patch.object(rt, "stage_link", interrupt), self.assertRaises(OSError):
            self.command()
        self.assertTrue(all(p.read_bytes() == b"same" for p in self.jars))
        self.assertEqual(self.command()["linked"], 3)
        self.assertEqual(rt.run("verify")["shared"], 4)

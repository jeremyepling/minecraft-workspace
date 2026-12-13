import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "versioning"))
import bump_patch as patch


class PatchTest(unittest.TestCase):
    repo = "jeremyepling/builders-workshop"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        patch.git("init", "--bare", "-q", "--initial-branch=main", "remote")
        patch.git("init", "-q", "--initial-branch=main", "mod")
        os.chdir("mod")
        patch.git("remote", "add", "origin", "../remote")
        patch.git("config", "user.name", "Test")
        patch.git("config", "user.email", "test@example.com")
        patch.git("config", "commit.gpgsign", "false")
        Path(patch.PROPERTIES).write_bytes(b"mod_id=builders_workshop\nmod_version=0.0.9\nfoo=bar\n")
        self.commit("initial")

    def commit(self, name):
        patch.git("add", ".")
        patch.git("commit", "-qm", name)
        return patch.git("rev-parse", "HEAD").decode().strip()

    def event(self, name):
        before = patch.git("rev-parse", "HEAD").decode().strip()
        return dict(before=before, after=self.commit(name), ref="refs/heads/main")

    def test_only_shipped_changes(self):
        for path in ["src/main/foo", "src/neoforge/foo", "src/generated/resources/a",
                     "gradle/toolkit/toolkit.properties", "fabric.gradle", "versions/26.3-fabric/target/x"]:
            self.assertTrue(patch.shipped(path), path)
        for path in ["src/playtest/a", "src/fabricTest/b", "src/test/c", ".github/workflows/patch.yml",
                     "README.md", "docs/testing.md", "scripts/test.ps1"]:
            self.assertFalse(patch.shipped(path), path)
        Path("README.md").touch()
        self.assertFalse(patch.eligible(self.event("docs"), self.repo))
        Path("build.gradle").touch()
        event = self.event("game")
        self.assertFalse(patch.eligible(dict(event, ref="refs/heads/feature/test"), self.repo))
        self.assertTrue(patch.eligible(event, self.repo))
        Path("build.gradle").write_text("updated")
        Path(patch.PROPERTIES).write_text("mod_id=builders_workshop\nmod_version=0.1.0\n")
        self.assertFalse(patch.eligible(self.event("release"), self.repo))

    def test_two_pushes_out_of_order_and_retries(self):
        Path("src/main").mkdir(parents=True)
        Path("src/main/file").write_text("1")
        self.commit("first in batch")
        Path("src/main/file").write_text("2")
        first = self.event("feature")
        first["before"] = patch.git("rev-parse", "HEAD~2").decode().strip()
        Path("src/main/file").write_text("3")
        second = self.event("another feature")
        patch.git("push", "-q", "origin", "main")
        for event in [second, first, first, second]:
            patch.publish(event, self.repo)
        patch.git("fetch", "origin", "main")
        self.assertEqual(patch.git("show", "FETCH_HEAD:gradle.properties").splitlines(),
                         [b"mod_id=builders_workshop", b"mod_version=0.0.11", b"foo=bar"])
        self.assertEqual(patch.git("show", "FETCH_HEAD:src/main/file"), b"3")
        self.assertEqual(patch.git("rev-list", "--count", "main..FETCH_HEAD").strip(), b"2")

    def test_reject_invalid_version(self):
        for data in [b"", b"mod_version=latest", b"mod_version=0.1.2\nmod_version=1.0.0"]:
            with self.assertRaises(ValueError):
                patch.version(data)
        self.assertEqual(patch.version(b"mod_version=1.2.3\r\n"), (1, 2, 3))


if __name__ == "__main__":
    unittest.main()

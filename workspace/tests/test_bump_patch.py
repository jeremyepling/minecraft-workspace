import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch as mock_patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "versioning"))
import bump_patch as patch


class PatchTest(unittest.TestCase):
    repo = "jeremyepling/block-and-brush"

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
        Path(patch.PROPERTIES).write_bytes(b"mod_id=block_and_brush\nmod_version=0.0.9\nfoo=bar\n")
        self.commit("initial")

    def commit(self, name):
        patch.git("add", ".")
        patch.git("commit", "-qm", name)
        return patch.git("rev-parse", "HEAD").decode().strip()

    def event(self, name):
        before = patch.git("rev-parse", "HEAD").decode().strip()
        return dict(before=before, after=self.commit(name), ref="refs/heads/main")

    def test_brine_versions_client_and_host_together(self):
        path = Path(patch.CLIENT_VERSION)
        path.parent.mkdir()
        path.write_bytes(b"0.1.14\r\n")
        self.commit("initial client")
        Path("scripts").mkdir()
        Path("scripts/pack-voice.mjs").write_text("export {}")
        self.assertTrue(patch.eligible(self.event("voice update"), patch.BRINE))
        self.assertTrue(patch.shipped("pack-client/src/legacy/Commands.java", patch.BRINE))
        self.assertFalse(patch.shipped("pack-client/src/test/Commands.java", patch.BRINE))
        Path("README.md").write_text("text")
        self.assertFalse(patch.eligible(self.event("docs"), patch.BRINE))
        self.assertEqual(patch.patched(path.read_bytes(), patch.CLIENT_VERSION), ("0.1.15", b"0.1.15\r\n"))
        path.write_bytes(b"0.2.0\n")
        Path("scripts/pack-voice.mjs").write_text("export { }")
        self.assertFalse(patch.eligible(self.event("explicit release"), patch.BRINE))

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
        Path(patch.PROPERTIES).write_text("mod_id=block_and_brush\nmod_version=0.1.0\n")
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
                         [b"mod_id=block_and_brush", b"mod_version=0.0.11", b"foo=bar"])
        self.assertEqual(patch.git("show", "FETCH_HEAD:src/main/file"), b"3")
        self.assertEqual(patch.git("rev-list", "--count", "main..FETCH_HEAD").strip(), b"2")

    @mock_patch("workbench_changes.verified_merge")
    def test_local_merge_before_build(self, verify):
        before = patch.git("rev-parse", "HEAD").decode().strip()
        for name, expected in [("build.gradle", 10), ("README.md", 10)]:
            branch = "feature/" + name
            patch.git("switch", "-qc", branch)
            Path(name).touch()
            self.commit(name)
            # The local feature has never been pushed.
            patch.git("switch", "-q", "main")
            patch.merge_local(self.repo, branch)
            verify.assert_called_with(self.repo, branch, before, patch.git("rev-parse", branch).decode().strip())
            self.assertEqual(patch.version(Path(patch.PROPERTIES).read_bytes()), (0, 0, expected))
            self.assertEqual(patch.git("status", "--porcelain"), b"")
            after = patch.git("rev-parse", "HEAD").decode().strip()
            self.assertFalse(patch.eligible(dict(before=before, after=after, ref="refs/heads/main"), self.repo))
            before = after

    def test_wide_check_advisory(self):
        from unittest.mock import patch as mock
        day = 86400
        with mock("builtins.print") as notice:
            for n in range(4):
                patch.wide_check(now=day+n)
            notice.assert_not_called()
            patch.wide_check(now=day+4)
            patch.wide_check(now=day+5)
            notice.assert_called_once()
            patch.wide_check(record=True, now=2*day)
            patch.wide_check(now=15*day)
            notice.assert_called_once()
            patch.wide_check(now=16*day)
            self.assertEqual(notice.call_count, 2)

    def test_reject_invalid_version(self):
        for data in [b"", b"mod_version=latest", b"mod_version=0.1.2\nmod_version=1.0.0"]:
            with self.assertRaises(ValueError):
                patch.version(data)
        self.assertEqual(patch.version(b"mod_version=1.2.3\r\n"), (1, 2, 3))


if __name__ == "__main__":
    unittest.main()

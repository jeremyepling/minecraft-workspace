"""Integration Preview compares live Git and installed bytes, independently of promotion."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from playtest import sync_jar
import workbench_network as graph
import workbench_preview as preview


class PreviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "workspace/.workbench"
        self.home.mkdir(parents=True)
        self.main = self.root / "hammer/main"
        self.main.mkdir(parents=True)
        self.project = dict(key="hammer", modId="hammer", kind="mod", branch="main",
                            checkout="hammer/main", repository="jeremyepling/hammer")
        (self.home.parent / "ecosystem.json").write_text(json.dumps(dict(projects=[self.project])))
        self.git(self.main, "init", "-b", "main")
        (self.main / "gradle.properties").write_text("mod_version=1.2.3\n")
        self.git(self.main, "add", ".")
        self.rev = self.commit(self.main)
        self.profile = self.root / "profiles/1.21.1 NeoForge"
        (self.profile / "mods").mkdir(parents=True)
        self.jar = self.profile / "mods/renamed.jar"
        self.digest = self.build(self.jar, "A")
        self.evidence = dict(queue=[], jobs=[], directJars={})

    def git(self, path, *args):
        return subprocess.check_output(["git", "-c", "user.name=Tester", "-c", "user.email=test@example.com",
                                        *args], cwd=path, text=True, stderr=subprocess.STDOUT).strip()

    def commit(self, path):
        self.git(path, "commit", "--allow-empty", "-m", "revision")
        return self.git(path, "rev-parse", "HEAD")

    def build(self, path, payload):
        with ZipFile(path, "w") as z:
            z.writestr("META-INF/neoforge.mods.toml", '[[mods]]\nmodId="hammer"\nversion="1.2.3"')
            z.writestr("payload", payload)
        return hashlib.sha512(path.read_bytes()).hexdigest()

    def receipt(self, branch, revision, digest, queued=False):
        key = str(len(self.evidence["jobs"]))
        spec = dict(branch=branch, revision=revision, mod="hammer", dirty=False,
                    scope="Iterate" if queued else "Full", targets=[preview.TARGET])
        jars = {preview.TARGET: dict(sha512=digest)}
        if queued:
            self.evidence["queue"].append(dict(id=key, spec=dict(spec, modId="hammer"), kind="parity",
                                               mod="hammer", state="PASS", artifacts=jars))
        else:
            self.evidence["directJars"][key] = jars
        self.evidence["jobs"].insert(0, dict(spec, id=key, local=False, queueId=key if queued else None,
                                             outcome="PASS", counts={preview.TARGET: 1}))

    def comparison(self, local=True):
        jar = graph.installed(self.profile)[0]["hammer"]
        return preview.compare_profiles(self.home, self.project, {"preview": jar}, self.evidence, local=local)["preview"]

    def test_riverside_and_preview_share_live_tips_but_have_independent_identity(self):
        other = self.root / "profiles/registered-pack"
        (other / "mods").mkdir(parents=True)
        jar = other / "mods/misleading-name.jar"
        earlier = self.build(jar, "B")
        self.receipt("main", self.rev, self.digest)
        self.receipt("feature/previous", "e"*40, earlier, queued=True)
        data = dict(self.evidence, revisions={"hammer": self.rev})
        env = dict(os.environ, PLAYTEST_PROFILES_DIR=str(self.profile.parent), LOCALAPPDATA=str(self.root))
        self.enterContext(patch.object(os, "environ", env))
        self.enterContext(patch.object(graph, "riverside_profile", return_value=other))
        self.enterContext(patch.object(graph, "development", return_value={}))

        def snapshot(local=True):
            with patch.object(preview, "heads", wraps=preview.heads) as heads:
                result = graph.network(data, self.home, local=local)["nodes"][0]["promotion"]
                self.assertEqual(heads.call_count, 1)
            return result

        p = snapshot()
        self.assertEqual(p["preview"], p["riverside"])
        self.assertEqual(p["comparison"]["state"], "match")
        pack = p["riversideComparison"]
        self.assertEqual((pack["state"], pack["sha512"]), ("different", earlier))
        self.assertEqual(pack["matches"][0]["branch"], "feature/previous")
        hosted = snapshot(False)
        self.assertEqual(hosted["riversideComparison"], dict(
            state="different", main=dict(version="1.2.3", revision=self.rev)))
        for private in (self.digest, earlier, "feature/previous", "registered-pack"):
            self.assertNotIn(private, str(hosted))

        stat = jar.stat()
        jar.write_bytes(self.jar.read_bytes())
        os.utime(jar, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(snapshot()["riversideComparison"]["state"], "match")
        (other / "mods/duplicate.jar").write_bytes(self.jar.read_bytes())
        self.assertEqual(snapshot()["riversideComparison"]["state"], "duplicate")
        jar.unlink()
        self.assertEqual(snapshot()["riversideComparison"]["state"], "match")
        self.commit(self.main)
        self.assertEqual(snapshot()["riversideComparison"]["state"], "unbuilt")
        (other / "install-journal.json").touch()
        self.assertEqual(snapshot()["riversideComparison"]["state"], "unavailable")

    def test_renamed_same_version_changed_bytes_disabled_duplicate_and_journal(self):
        self.receipt("main", self.rev, self.digest)
        self.build(self.jar.with_suffix(".jar.disabled"), "B")
        self.assertEqual(self.comparison()["state"], "match")
        stat = self.jar.stat()
        self.build(self.jar, "B")
        os.utime(self.jar, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.comparison()["state"], "different")
        self.build(self.jar.with_name("copy.jar"), "A")
        self.assertEqual(self.comparison()["state"], "duplicate")
        (self.profile / "install-journal.json").touch()
        self.assertEqual(graph.installed(self.profile), ({}, 0))

    def test_earlier_feature_match_survives_tip_change_without_claiming_current(self):
        branch, folder = "feature/private", self.root / "hammer/work"
        self.git(self.main, "worktree", "add", "-b", branch, str(folder))
        rev = self.commit(folder)
        self.receipt("main", self.rev, "a"*128)
        self.receipt(branch, rev, self.digest, queued=True)
        self.assertEqual(self.comparison()["branches"][0]["state"], "match")
        tip = self.commit(folder)
        self.assertEqual(self.comparison()["branches"][0]["state"], "unbuilt")
        self.receipt(branch, tip, "b"*128, queued=True)
        result = self.comparison()
        self.assertEqual(result["state"], "different")
        self.assertEqual(result["branches"][0]["revision"], tip)
        self.assertEqual(result["branches"][0]["state"], "different")
        self.assertEqual(result["matches"], [dict(branch=branch, revision=rev, source="Parity")])
        (folder / "untracked").touch()
        self.assertEqual(self.comparison()["branches"][0]["state"], "dirty")
        hosted = self.comparison(local=False)
        self.assertEqual(hosted, dict(state="different", main=dict(revision=self.rev, version="1.2.3")))

    def test_identical_builds_conflicting_hashes_and_live_main_after_snapshot(self):
        self.receipt("main", self.rev, self.digest)
        tip = self.commit(self.main)
        self.assertEqual(self.comparison()["state"], "unbuilt")
        self.receipt("main", tip, self.digest, queued=True)
        self.assertEqual({m["revision"] for m in self.comparison()["matches"]}, {tip, self.rev})
        self.receipt("main", tip, "a"*128)
        self.assertEqual(self.comparison()["state"], "multiple")
        (self.main / "untracked").touch()
        self.assertEqual(self.comparison()["state"], "dirty")

    def test_saved_snapshot_cannot_supply_an_obsolete_main_or_private_review(self):
        self.receipt("main", self.rev, self.digest)
        tip = self.commit(self.main)
        data = dict(self.evidence, revisions={"hammer": self.rev},
                    isolatedReviews={"secret": {"branch": "feature/private"}})
        env = dict(os.environ, PLAYTEST_PROFILES_DIR=str(self.profile.parent))
        with patch.object(os, "environ", env), \
                patch.object(graph, "development", return_value={}):
            node = graph.network(data, self.home)["nodes"][0]
        self.assertEqual(node["revision"], tip)
        self.assertEqual(node["promotion"]["comparison"]["state"], "unbuilt")
        self.assertNotIn("private", str(node))
        self.assertNotIn(self.digest, str(node))

    def test_no_trust_in_incomplete_dirty_failed_or_unlinked_receipts(self):
        self.receipt("main", self.rev, self.digest, queued=True)
        job, run = self.evidence["queue"][0], self.evidence["jobs"][0]
        for item, changes in ((job, dict(state="FAIL")), (job["spec"],dict(revision="b"*40)),
                              (job["spec"],dict(modId="other")), (run,dict(local=True)), (run,dict(dirty=True)),
                              (run,dict(counts={})), (run,dict(outcome="OPEN")), (run,dict(queueId="other"))):
            with self.subTest(changes=changes), patch.dict(item, changes):
                self.assertEqual(self.comparison()["state"], "unbuilt")

    def test_direct_install_requires_clean_unchanged_pin_and_verified_source(self):
        source = self.main / "build/sample.jar"
        source.parent.mkdir()
        (self.main / ".git/info/exclude").write_text("build/\n")
        source.write_bytes(self.jar.read_bytes())
        with patch.object(sync_jar, "_REGISTRY", self.home.parent / "ecosystem.json"):
            for pin, digest in (((self.main, "a"*40, "main"), self.digest),
                                ((self.main, self.rev, "feature/other"), self.digest),
                                ((self.main, self.rev, "main"), "c"*128)):
                sync_jar.record_preview(pin, source, "hammer", digest)
            self.assertEqual(self.comparison()["state"], "unbuilt")
            sync_jar.record_preview((self.main, self.rev, "main"), source, "hammer", self.digest)
            result = self.comparison()
            self.assertEqual(result["state"], "match")
            self.assertEqual(result["matches"][0]["source"], "Gradle build")

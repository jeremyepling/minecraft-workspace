"""Exercise protected production planning with a real disposable tag and no registry access."""
from contextlib import chdir
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import publish

SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHARED / "workspace/tools"))
import workbench as wb
import workbench_release as release
import workbench_release_binding as binding


class ProductionBinding(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "source"
        self.env = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.org",
                        GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.org")
        self.enterContext(patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                if not k.startswith(("GIT_", "GITHUB_"))} | self.env, clear=True))
        self.enterContext(patch.object(wb, "DATA", self.root))
        self.pin = "b"*40
        self.repo = "jeremyepling/hammer"
        self.version = "1.0.0"
        self.tag = "v1.0.0"
        self.target = "26.3-fabric"
        self.project = dict(repository=self.repo, modId="hammer", checkout=str(self.source),
                            targets=[self.target], branch="main")
        ci = self.source / ".github"
        (ci / "workflows").mkdir(parents=True)
        (ci / "workflows/production.yml").write_text(
            "    uses: jeremyepling/minecraft-workspace/.github/workflows/production.yml@" + self.pin + "\n")
        (ci / "mod-ci.json").write_text(json.dumps(dict(mod_id="hammer", targets=[
            dict(id=self.target, loader="fabric", minecraft="26.3")])))
        (ci / "mod-publishing.json").write_text(json.dumps(dict(
            name="Hammer", modId="hammer", changelog="CHANGELOG.md",
            modrinth=dict(productionProject="Prod1234"), curseforge=dict(project=123),
            dependencies={self.target:dict(modrinth=[], curseforge=[])})))
        (self.source / "CHANGELOG.md").write_text("## [1.0.0]\nNew hammer.\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        self.revision = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", self.revision)
        self.jar = self.root / "mod-artifacts" / ("mod-"+self.target) / "hammer-26.3-fabric-1.0.0.jar"
        self.jar.parent.mkdir(parents=True)
        self.write_jar(b"approved distribution bytes")
        gates = {name: dict(status="PASS") for name in binding.GATES}
        gates["builds"]["targets"] = {self.target:"PASS"}
        gates["editorial"]["review"] = dict(decision="approved", revision=self.revision, mod="hammer",
                                             reviewer="private reviewer", note="private path")
        gates["artifacts"]["jars"] = {self.target:dict(name=self.jar.name,
                sha512=hashlib.sha512(self.jar.read_bytes()).hexdigest(), private="private filename")}
        self.item = dict(status="READY", pending=[], blocked=[], revision=self.revision, mod="hammer",
                         version=self.version, gates=gates)
        self.reviewed = release.production_record(self.item, self.project)
        self.env.update(CHANNEL="production", MOD_VERSION=self.version, GITHUB_SHA=self.revision,
                        GITHUB_REPOSITORY=self.repo, CONFIG_PATH=".github/mod-publishing.json",
                        PUBLISH="false", GITHUB_OUTPUT=str(self.root / "output"))
        self.enterContext(patch.dict(os.environ, self.env))
        self.enterContext(patch("publish.git", side_effect=self.read_git))
        self.enterContext(patch("publish.report"))
        self.enterContext(patch("publish.request_json", side_effect=AssertionError("network access")))
        self.enterContext(patch("publish.preflight_modrinth", side_effect=AssertionError("publish attempted")))
        self.enterContext(patch("publish.github_release", side_effect=AssertionError("publish attempted")))
        self.enterContext(patch("publish.verify_github_assets", side_effect=AssertionError("publish attempted")))
        self.enterContext(patch("publish.upload", side_effect=AssertionError("publish attempted")))
        self.enterContext(chdir(self.root))

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.source, *args], text=True).strip()

    def read_git(self, source, *args):
        if source == SHARED:
            self.assertEqual(args, ("rev-parse", "HEAD"))
            return self.pin
        if args[0] == "ls-remote":
            self.assertEqual(args[1], "https://github.com/" + self.repo + ".git")
            return self.git("show-ref", "--dereference", "--verify", args[2])
        return self.git(*args)

    def write_jar(self, content):
        self.jar.write_bytes(content)
        self.jar.with_name("metadata.json").write_text(json.dumps(dict(
            target=self.target, loader="fabric", minecraft="26.3", game_versions=["26.3"],
            version=self.version, commit=self.revision, mod_id="hammer", jar=self.jar.name,
            sha256=hashlib.sha256(content).hexdigest())))

    def annotate(self, record):
        message = self.root / "production-tag.json"
        message.write_bytes(binding.canonical(record) + b"\n")
        self.git("tag", "-a", self.tag, "-F", str(message), self.revision)
        return self.git("rev-parse", "refs/tags/"+self.tag)

    def test_no_publish_rehearsal_and_replaced_jar_with_matching_ci_metadata(self):
        digest = self.annotate(self.reviewed)
        self.assertNotIn(b"private", binding.canonical(self.reviewed))
        with patch.object(wb, "catalog", return_value=({"hammer":self.project}, [])), \
                patch.object(wb, "snapshot", return_value={}), \
                patch.object(release, "gather", return_value=dict(items=[copy.deepcopy(self.item)], dependencies=[])):
            local = release.report("hammer", verify_tag=True)
        self.assertEqual(local["items"][0]["verifiedTagObject"], digest)
        publish.main()
        self.assertEqual((self.root / "output").read_text().strip(), "tag_object="+digest)
        with patch.dict(os.environ, PUBLISH="true", PLANNED_TAG=digest):
            self.write_jar(b"different distribution bytes")
            with self.assertRaisesRegex(ValueError, "reviewed JARs"):
                publish.main()

    def test_lightweight_and_moved_tag(self):
        self.git("tag", self.tag)
        with self.assertRaisesRegex(ValueError, "annotated"):
            publish.main()
        self.git("tag", "-d", self.tag)
        self.annotate(self.reviewed)
        with patch.dict(os.environ, PUBLISH="true", PLANNED_TAG="c"*40):
            with self.assertRaisesRegex(publish.ReleaseError, "changed after"):
                publish.main()

    def test_wrong_revision_stale_runner_or_changed_gate_rejected(self):
        for change in [dict(revision="a"*40), dict(workflow="d"*40), dict(status="BLOCKED"),
                       dict(providerPolicy="0"*64), dict(runners="0"*64), dict(pending=["watch"]),
                       dict(gates=dict(self.reviewed["gates"], gameplay="FAIL"))]:
            self.annotate(dict(self.reviewed, **change))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "readiness decision"):
                publish.main()
            self.git("tag", "-d", self.tag)

    def test_reassess_before_export_and_fail_closed(self):
        def packet(mod, output, base=None):
            output.write_text("draft")
            return dict(revision=self.revision, output=str(output))
        stale = copy.deepcopy(self.item)
        stale["gates"]["gameplay"]["status"] = "BLOCKED"
        with patch("workbench_marketing.packet", side_effect=packet), \
                patch.object(release, "report", return_value=dict(items=[stale])):
            with self.assertRaisesRegex(ValueError, "Readiness gates"):
                release.export_packet(self.item, self.project)
            self.assertFalse(list(self.root.rglob("production-tag.json")))
        with patch("workbench_marketing.packet", side_effect=packet), \
                patch.object(release, "report", return_value=dict(items=[self.item])):
            directory = Path(release.export_packet(self.item, self.project))
        self.assertEqual((directory/"production-tag.json").read_bytes(), binding.canonical(self.reviewed)+b"\n")
        for change in (dict(status="BLOCKED"), dict(pending=["watch"]), dict(blocked=["compatibility"])):
            with self.assertRaises(ValueError):
                release.production_record(dict(self.item, **change), self.project)
        self.item["gates"]["editorial"]["review"]["revision"] = "b"*40
        with self.assertRaisesRegex(ValueError, "editorial"):
            release.production_record(self.item, self.project)

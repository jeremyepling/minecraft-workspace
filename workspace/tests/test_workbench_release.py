import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import workbench as wb
import workbench_mcp as mcp
import workbench_release as release

REV = "a" * 40
TARGET = "26.3-fabric"


class ReadinessTest(unittest.TestCase):
    def test_packaged_server_requires_exact_jar_runtime_and_identity(self):
        folder = wb.DATA / "versions" / TARGET
        folder.mkdir(parents=True)
        (folder / "gradle.properties").write_text("fabric_loader_version=1\nfabric_api_version=2\n")
        project = dict(checkout=str(wb.DATA), targets=[TARGET])
        jars = {TARGET: dict(name="dog.jar", sha512="b"*128)}
        row = dict(target=TARGET, jar="dog.jar", sha512="b"*128, revision=REV, minecraft="26.3",
                   loader="fabric", version="1", api="2", status="PASS", mod="frenchies",
                   summoned=[1, 2, 3, 4], reopened=[1, 2, 3, 4])
        for wrong in (dict(sha512="a"*128), dict(jar="old.jar"), dict(revision="d"*40),
                      dict(reopened=[1,2,3,5]), dict(reopened=[True,2,3,4]), dict(status="FAIL"), dict(api="3"),
                      dict(version="10"), dict(loader="neoforge"), dict(summoned=[], reopened=[])):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                release.validate_server(dict(row, **wrong), wb.DATA, REV, jars)
        with wb.database() as con:
            wb.append(con, "packaged-server", wb.now(), row)
        pinned = dict(status="PASS", jars=jars)
        self.assertEqual(release.server_summary("frenchies", REV, project, pinned)["status"], "PASS")
        self.assertEqual(release.server_summary("frenchies", "c"*40, project, pinned)["missing"], [TARGET])
        jars[TARGET]["sha512"] = "f"*128
        self.assertEqual(release.server_summary("frenchies", REV, project, pinned)["status"], "REVIEW")

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        local = Path(temp)
        self.enterContext(patch.multiple(wb, DATA=local, DB=local / "history.sqlite3"))
        self.coverage = dict(mod="hammer", revision=REV, targets=[TARGET], builds={TARGET: "PASS"},
                             twoPlayerGameTest="PASS", twoPlayerIds=["live"], twoPlayerTarget=TARGET,
                             explorationRuns=3)
        self.data = dict(restarts=[dict(id="restart", mod="hammer", revision=REV, target=TARGET,
                                       scenario="field-day-two-player", players=2, outcome="PASS")],
                         maintenance=[], matrix=[dict(mods=["hammer"], check="companions", target=TARGET, status="PASS")])
        self.review = dict(decision="approved", mod="hammer", revision=REV)

    def result(self, **overrides):
        gates = {name: dict(status="PASS", revision=REV) for name in ("watch","dependencies","artifacts")}
        gates["marketing"] = dict(status="REVIEW", revision=REV)
        return release.evaluate(self.data, self.coverage, dict(gates, **overrides), self.review)

    def test_new_evidence_required(self):
        self.data["matrix"].append(dict(mods=["hammer","wands"], check="building-tools",target=TARGET,status="FAIL"))
        self.assertEqual(self.result()["status"], "READY")

    def test_both_loaders_required_for_integrations(self):
        self.data["integrations"] = [dict(mods=["hammer"], suite="companions", target=target, status=status)
                                    for target, status in [(TARGET,"PASS"), ("26.3-neoforge","PENDING")]]
        self.assertIn("compatibility", self.result()["pending"])
        self.data["integrations"][1]["status"] = "FAIL"
        self.assertIn("compatibility", self.result()["blocked"])
        self.data["integrations"][1]["status"] = "PASS"
        self.assertEqual(self.result()["status"], "READY")

    def test_old_review(self):
        self.review["revision"] = "b"*40
        self.assertEqual(set(self.result()["pending"]), {"editorial","marketing"})
        self.assertIn("watch", self.result(watch=dict(status="PASS", revision="c"*40))["pending"])
        self.assertIn("dependencies", self.result(dependencies=dict(status="UNKNOWN", revision=REV))["pending"])

    def test_approval_does_not_clear_failure_or_missing_compatibility(self):
        self.data["matrix"][0]["status"] = "STALE"
        self.assertIn("compatibility", self.result()["pending"])
        self.data["matrix"][0]["status"] = "FAIL"
        self.data["restarts"].insert(0, dict(self.data["restarts"][0], outcome="FAIL", id="bad"))
        self.coverage["builds"].clear()
        self.data["maintenance"].append(dict(mod="hammer", priority=0))
        result = self.result(marketing=dict(revision=REV, status="BLOCKED"))
        self.assertEqual(set(result["blocked"]), {"builds","alerts","compatibility","gameplay","marketing"})
        self.assertEqual(result["gates"]["gameplay"]["failures"], ["bad"])

    def test_frenchies_needs_two_players_but_not_live_case(self):
        self.coverage.update(mod="frenchies",twoPlayerGameTest="UNTESTED")
        row = self.data["restarts"][0]
        row.update(mod="frenchies",players=0)
        self.assertIn("gameplay", self.result()["pending"])
        row["players"] = 2
        self.assertEqual(self.result()["gates"]["gameplay"]["status"],"PASS")
        row["revision"] = "stale"
        self.assertIn("gameplay", self.result()["pending"])

    def test_patch_requires_the_entire_tree_to_match(self):
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.enterContext(patch.dict(os.environ, env, clear=True))
        def git(*cmd):
            return subprocess.check_output(["git", "-C", wb.DATA, "-c", "user.name=Fixture",
                                            "-c", "user.email=test@example.org", *cmd]).decode().strip()
        git("init", "-q")
        props = wb.DATA / "gradle.properties"
        props.write_bytes(b"mod_version=1.2.3\npin=42\n")
        git("add", ".")
        git("commit", "-qm", "source")
        parent = git("rev-parse", "HEAD")
        for suffix, extra, expected in [
                (b"4\npin=42\n", False, (parent, "1.2.3", "1.2.4")),
                (b"4\npin=43\n", False, None), (b"4\npin=42\n", True, None),
                (b"7\npin=42\n", False, None)]:
            git("checkout", "-q", "--detach", parent)
            props.write_bytes(b"mod_version=1.2." + suffix)
            if extra:
                (wb.DATA / "resource.json").write_text("{}")
            git("add", ".")
            git("commit", "-qm", "bump")
            self.assertEqual(release.patch_parent(wb.DATA, git("rev-parse", "HEAD")), expected)

    def test_parent_context_never_promotes_an_unverified_delivery(self):
        parent = "b"*40
        project = dict(kind="mod", targets=[TARGET], checkout=str(wb.DATA), modId="hammer")
        self.data.update(jobs=[dict(mod="hammer", revision=parent, local=False, targets=[TARGET],
                                    outcome="PASS")], queue=[], integrations=[], revisions={"hammer": REV})
        self.coverage["builds"] = {}
        with patch.object(release, "patch_parent", return_value=(parent, "1.2.3", "1.2.4")), \
                patch.object(wb, "catalog", return_value=({"hammer":project}, [])):
            with wb.database():
                pass
            result = release.compare_patch(self.data, project, self.coverage)
        self.assertEqual(result["targets"][TARGET],
                         dict(source="PASS", delivery="UNTESTED", archive="MISSING"))
        self.assertIn("builds", self.result()["blocked"])

    def test_patch_context_rechecks_pins_runner_and_receipt(self):
        import workbench_integrations as checks
        parent = "b"*40
        prior = dict(revisions={"hammer":parent}, suite="case", target=TARGET, id="receipt", key="key",
                     pins={"provider":["1"]}, runnerInputs="first", status="PASS", mods=["hammer"])
        data = dict(revisions={"hammer":REV}, integrations=[dict(prior, status="PENDING")])
        for field in ("runnerInputs", "pins", "evidence", None):
            planned = dict(prior)
            if field in ("runnerInputs", "pins"):
                planned[field] = "changed"
            with patch.object(checks, "suites", return_value={"case":{}}), \
                    patch.object(checks, "plan_row", return_value=planned), \
                    patch.object(checks, "verify_evidence", side_effect=ValueError if field=="evidence" else None):
                row, = release.integration_context("hammer", parent, data, [prior], {}, [])
            self.assertEqual(row.get("stale"), [field] if field else None)
            self.assertEqual(row["delivery"], "PENDING")

    def test_jar_identity_content_and_latest_job(self):
        project = dict(targets=[TARGET],modId="hammer")
        work = wb.DATA / "jar.zip"
        with zipfile.ZipFile(work, "w") as jar:
            jar.writestr("fabric.mod.json",json.dumps(dict(id="hammer",version="1.0")))
        sha = hashlib.sha512(work.read_bytes()).hexdigest()
        dest = release.artifact_path(sha)
        dest.parent.mkdir()
        work.rename(dest)
        spec = dict(scope="Full", dirty=None, revision=REV)
        jar = dict(sha512=sha, name="hammer-26.3-fabric-1.0.jar")
        job = dict(kind="parity", mod="hammer", id="source", spec=spec, state="PASS", artifacts={TARGET:jar})
        self.data["queue"] = [job]

        def check():
            return release.artifacts(self.data,project,"hammer",REV,"1.0")["status"]
        self.assertEqual(check(),"PASS")
        jar["name"] = "hammer-26.3-fabric-1.1.jar"
        self.assertEqual(release.artifacts(self.data,project,"hammer",REV,"1.1")["status"],"BLOCKED")
        jar["name"] = "hammer-26.3-fabric-1.0.jar"
        self.data["queue"].insert(0,dict(job,state="FAIL"))
        self.assertEqual(check(),"BLOCKED")
        self.data["queue"].pop(0)
        jar["name"] = "stale.jar"
        self.assertEqual(check(),"BLOCKED")
        jar["name"] = "hammer-26.3-fabric-1.0.jar"
        dest.write_bytes(b"changed")
        self.assertEqual(check(),"BLOCKED")

    def test_review_history_requires_pinned_input(self):
        with patch.object(release, "require_clean") as clean:
            for decision in ("approved","changes"):
                release.editorial("hammer", REV, decision, "Reviewer", "Checked the footage")
            clean.assert_called_with(unittest.mock.ANY, "hammer", REV)
        with wb.database(True) as con:
            self.assertEqual([r["decision"] for r in wb.rows(con,"editorial")], ["changes","approved"])
        for revision in ("HEAD","", REV+"+dirty"):
            with self.assertRaises(ValueError):
                release.editorial("hammer",revision,"approved","Reviewer","Invalid input")
        with self.assertRaises(ValueError):
            release.editorial("hammer", REV,"approved"," ","no owner")

    def test_mcp_has_no_launch_or_approval_path(self):
        for tool in ("minecraft_release","minecraft_marketing","minecraft_dependencies","minecraft_watch"):
            self.assertIn(tool, mcp.TOOLS)
            for extra in ("run","export","refresh","checkout","reviewer"):
                with self.assertRaises(ValueError):
                    mcp.call(tool,dict(mod="hammer", **{extra:True}))
            with self.assertRaises(ValueError):
                mcp.call(tool,dict(mod="../hammer"))
            with self.assertRaises(ValueError):
                mcp.call(tool,dict(mod="wands"))
        self.assertNotIn("minecraft_release_review",mcp.TOOLS)

    def test_changed_candidate_or_failure_invalidates_review(self):
        gate = dict(mod="hammer",revision=REV,status="REVIEW",items=[{"candidate":"1.2.3"}])
        key = release.reviewed_gate("dependencies",gate,[])["reviewKey"]
        reviews = [dict(self.review, area="dependencies",evidence=key)]
        self.assertEqual(release.reviewed_gate("dependencies",dict(gate,checked_at="today"),reviews)["status"],"PASS")
        gate["items"][0]["tested"] = {"version": "1.2.2"}
        self.assertEqual(release.reviewed_gate("dependencies",gate,reviews)["status"],"PASS")
        gate["items"][0]["candidate"] = "1.2.4"
        self.assertEqual(release.reviewed_gate("dependencies",gate,reviews)["status"],"REVIEW")
        self.assertEqual(release.reviewed_gate("dependencies",dict(gate,status="BLOCKED"),reviews)["status"],"BLOCKED")
        self.assertNotIn("reviewKey",release.reviewed_gate("watch",gate,reviews))

    def test_export_is_local_and_repeatable(self):
        item = dict(mod="hammer",revision=REV, status="REVIEW")
        def write(mod,output,base=None):
            output.write_text("Draft")
            return dict(output=str(output), revision=REV)
        with patch.object(release,"require_clean"), patch("workbench_marketing.packet",side_effect=write):
            first = Path(release.export_packet(item,{}))
            second = Path(release.export_packet(item,{}))
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_relative_to(wb.DATA))
        self.assertEqual(json.loads((first/"readiness.json").read_text())["revision"],REV)
        self.assertEqual((first/"marketing.md").read_text(),"Draft")

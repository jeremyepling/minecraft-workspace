import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_flow as flow
import workbench_queue as queue
import workbench_mcp as mcp


class FlowTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "workspace"
        path.mkdir()
        self.enterContext(patch.multiple(wb, HOME=path, DATA=path, DB=path / "db"))
        self.enterContext(patch.dict(os.environ, {k:v for k,v in os.environ.items() if not k.startswith("GIT_")},
                                     clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        (path / "ecosystem.json").write_bytes((Path(__file__).resolve().parents[1] / "ecosystem.json").read_bytes())
        self.root = path / "mod"
        self.root.mkdir()
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.root),*args],text=True).strip()
        git("init","-q","-b","main")
        git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","--allow-empty","--no-gpg-sign","-qm","test")
        self.spec = dict(kind="parity",mod="hammer",branch="main",scope="Full",offline=False,targets=["1.21.1-neoforge"],
                         revision=git("rev-parse","HEAD"),dirty=None,checkout=str(self.root),resources=[])
        self.enterContext(patch.object(queue,"build_spec",return_value=self.spec))
        self.enterContext(patch.object(flow.analysis,"regress",return_value={"checks":["control"]}))
        self.key = flow.start("hammer","main","Full","Transfer","Stone survives","owner")["id"]

    def test_specialist_roles_are_scoped_advice(self):
        initial = flow.show(self.key)
        self.assertIn("minecraft_visual_qa", initial["roles"])
        self.assertNotIn("minecraft_riverside_integration", initial["roles"])
        for mod in ("riverside", "minecraft-workspace", "quest-atlas", "minecraft-toolkit"):
            with self.subTest(mod=mod), patch.object(queue, "request", return_value=dict(self.spec, mod=mod)):
                row = flow.start(mod, "main", "Full", "Review", "Check assigned evidence", "owner")
                self.assertEqual("minecraft_visual_qa" in row["roles"], mod != "minecraft-toolkit")
                self.assertEqual("minecraft_riverside_integration" in row["roles"], mod == "riverside")
                self.assertEqual(row["next"], initial["next"])
                self.assertEqual(row["history"], [])
        self.assertNotIn("minecraft_riverside_integration", flow.ROLES)

    def inline(self, *args, **kwargs):
        # These compatibility fixtures use a single parity job and no installed toolchain.
        return flow.submit(*args, pilot=False, **kwargs)

    def test_explicit_partial_close_pins_latest_submission_without_creating_success(self):
        sub = self.inline(self.key)
        with self.assertRaisesRegex(ValueError, "active build"):
            flow.close(self.key, "stopped", partial=sub["id"])
        with wb.database() as con:
            queue.complete(con, queue.lookup(con, sub["queueId"]), "INTERRUPTED")
        (self.root / "dirty").write_text("later work")
        self.assertEqual(flow.show(self.key)["status"], "STALE")
        with self.assertRaises(ValueError):
            flow.close(self.key, "wrong", partial="old")
        with wb.database() as con:
            for target, revision, status in [("first", self.spec["revision"], "PASS"),
                                             ("second", self.spec["revision"], "RUNNING"),
                                             ("other", "unrelated", "PASS")]:
                wb.append(con, "integration", wb.now(), dict(suite="test", target=target,
                          status=status, revisions={"hammer": revision}))
        with patch.object(queue, "exclusive") as busy, self.assertRaisesRegex(ValueError, "active integration"):
            busy.return_value.__enter__.return_value = False
            flow.close(self.key, "busy", partial=sub["id"])
        flow.close(self.key, "stopped before restart", partial=sub["id"])
        result = flow.show(self.key)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["reason"], "stopped before restart")
        self.assertEqual({r["target"]: r["status"] for r in result["attempts"]},
                         {"first": "PASS", "second": "UNFINISHED"})
        self.assertEqual(result["build"], "INTERRUPTED")
        self.assertEqual(result["next"], [])
        with self.assertRaises(ValueError):
            flow.close(self.key, "again", partial=sub["id"])

    def test_pinned_submission_invalidation_and_handoff(self):
        key = self.key
        self.assertEqual(flow.show(key)["status"],"IMPLEMENT")
        sub = self.inline(key)
        with self.assertRaisesRegex(ValueError,"active attempt"):
            self.inline(key)
        with self.assertRaises(ValueError):
            flow.close(key,"too early")
        with self.assertRaises(ValueError):
            flow.report(key,"wrong","review","pass","reviewer","wrong submission")
        with wb.database() as con:
            job = queue.lookup(con,sub["queueId"])
            self.assertEqual(job["spec"],self.spec)
            queue.save(con,job,"PASS")
        flow.report(key,sub["id"],"review","blocked","reviewer","missing control")
        self.assertEqual(flow.show(key)["status"],"BLOCKED")
        flow.report(key,sub["id"],"review","pass","reviewer","inspected control")
        self.assertEqual(flow.show(key)["next"],["minecraft_playtester"])
        flow.report(key,sub["id"],"verify","pass","tester","checked transfer")
        self.assertEqual(mcp.call("minecraft_workflows",{"key":key})[0]["status"],"HANDOFF")
        (self.root/"edit").write_text("change")
        self.assertEqual(flow.show(key)["status"],"STALE")
        with self.assertRaises(ValueError):
            flow.close(key,"cannot close")
        (self.root/"edit").unlink()
        flow.close(key,"Completed")
        self.assertEqual(flow.show(key)["status"],"CLOSED")
        with self.assertRaises(ValueError):
            self.inline(key)

    def test_full_feature_submission_checks_changes_and_rechecks_handoff(self):
        branch = "feature/tools"
        subprocess.check_call(["git", "-C", str(self.root), "switch", "-qc", branch])
        self.spec["branch"] = branch
        key = flow.start("hammer", branch, "Full", "Tool", "Can select a tool", "owner")["id"]
        result = dict(revision=self.spec["revision"], passed=True, items=[])
        self.enterContext(patch("workbench_changes.main_snapshot", return_value={"revision":self.spec["revision"]}))
        with patch("workbench_changes.change", return_value=result) as change:
            attempt = self.inline(key, offline=True)
            change.assert_called_once_with("hammer", branch, run=True, offline=True)
            with wb.database() as con:
                queue.save(con, queue.lookup(con, attempt["queueId"]), "PASS")
            for step in ("review", "verify"):
                flow.report(key, attempt["id"], step, "pass", "owner", "done")
            self.assertEqual(flow.show(key)["status"], "HANDOFF")
            change.return_value = dict(result, passed=False)
            self.assertIn("integrations", flow.show(key)["next"])
            change.assert_called_with("hammer", branch)
            with self.assertRaises(ValueError):
                flow.close(key, "Should not merge")

    def test_reuse_demands_same_revision_and_resets_attestations(self):
        with wb.database() as con:
            for key,changes in (("old",dict(revision="b"*40)),("dirty",dict(dirty=True)),("scope",dict(scope="Iterate")),
                                ("other",dict(mod="frenchies")),("match",{})):
                wb.append(con,"parity",wb.now(),dict(self.spec, **changes),key)
                wb.append(con,"finish",wb.now(),dict(outcome="PASS",counts={"1.21.1-neoforge":4}),"end-"+key)
        for bad in ("old","dirty","scope","other","absent"):
            with self.assertRaises(ValueError):
                self.inline(self.key,bad)
        sub = self.inline(self.key,"match")
        flow.report(self.key,sub["id"],"review","pass","agent","reviewed")
        self.assertIsNone(self.inline(self.key,"match")["queueId"])
        self.assertEqual(flow.show(self.key)["checks"],{})
        with self.assertRaises(ValueError):
            flow.report(self.key,sub["id"],"verify","pass","agent","old")
        with wb.database(True) as con:
            self.assertFalse(list(wb.queue_rows(con)))

    def test_persistent_knowledge_scopes_and_supersession(self):
        first = flow.remember("hammer","regression","Dimension transfer","pending break",self.key)
        last = flow.remember("hammer","regression","Dimension transfer","stone survives",self.key,first["id"])
        result = mcp.call("minecraft_recall",dict(mod="hammer",query="STONE dimension"))
        self.assertEqual(result["items"][0]["id"],last["id"])
        self.assertEqual(flow.recall("transfer")["total"],1)
        self.assertEqual(flow.recall("transfer",archived=True)["total"],2)
        self.assertEqual(flow.recall("transfer",mod="frenchies")["total"],0)
        with self.assertRaises(ValueError):
            flow.remember("hammer","decision","Bad","Fork",self.key,first["id"])
        with self.assertRaises(ValueError):
            flow.remember("frenchies","decision","Bad","Wrong project",self.key)
        with self.assertRaises(ValueError):
            mcp.call("minecraft_workflows",dict(command="submit"))

    def test_auto_reuse_newer_failure_and_explicit_fresh(self):
        def record(key, outcome):
            with wb.database() as con:
                wb.append(con,"parity",wb.now(),self.spec,key)
                wb.append(con,"finish",wb.now(),dict(outcome=outcome,counts={"1.21.1-neoforge":4}),"end-"+key)
        record("clean", "PASS")
        self.assertEqual(self.inline(self.key)["parityId"], "clean")
        record("later", "FAIL")
        with self.assertRaises(ValueError):
            self.inline(self.key, "clean")
        record("fixed", "PASS")
        self.assertTrue(self.inline(self.key, fresh=True)["queueId"])
        with self.assertRaises(ValueError):
            mcp.call("minecraft_recall",dict(offset=-1))

    def test_dirty_source_and_unsafe_new_branch_rejected(self):
        self.spec["dirty"]="changed"
        with self.assertRaises(ValueError):
            self.inline(self.key)
        with self.assertRaises(ValueError):
            flow.start("hammer","feature/../../other","Full","Title","Check","Owner",True)

    def test_ownership_advice_uses_feature_pins_without_blocking(self):
        def pin(root, modules):
            path = root / "gradle/toolkit/toolkit.properties"
            path.parent.mkdir(parents=True)
            path.write_text(f"modules={modules}\nrevision=abc\n")
        pin(self.root, "input,radial")
        pin(wb.HOME.parent / "builders-workshop/main", "radial,inventory")
        for root, ending in [(self.root, b"\r\n"), (wb.HOME.parent / "builders-workshop/main", b"\n")]:
            source = root / "gradle/toolkit/sources/radial/Wheel.java"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"class Wheel {}" + ending)
        # The local feature checkout is clean after committing its pin.
        subprocess.check_call(["git","-C",str(self.root),"add","."])
        subprocess.check_call(["git","-C",str(self.root),"-c","user.name=Test","-c","user.email=test@example.invalid",
                               "commit","--no-gpg-sign","-qm","pin"])
        self.spec["revision"] = wb.ecosystem.git(self.root,"rev-parse","HEAD")
        work = flow.start("hammer","main","Full","Wheel geometry","Draw a hub","owner")
        self.assertEqual(work["ownership"]["modules"], {"radial":["builders-workshop","hammer"]})
        self.assertEqual(work["ownership"]["moduleSources"]["radial"]["status"], "MATCH")
        source.write_bytes(b"class Wheel {int x;}")
        drift = flow.workbench_ownership.review("hammer", self.root)
        self.assertEqual(drift["moduleSources"]["radial"]["status"], "DIFFERENT")
        self.assertNotIn("input", drift["moduleSources"])
        self.assertIn("frenchies",work["ownership"]["missingPins"])
        self.assertNotIn("minecraft_ecosystem_reviewer",work["next"])
        key = work["id"]
        sub = self.inline(key)
        with wb.database() as con:
            queue.save(con, queue.lookup(con, sub["queueId"]), "PASS")
        for step in ("review","verify"):
            flow.report(key,sub["id"],step,"pass","reviewer","done")
        self.assertEqual(flow.show(key)["status"],"HANDOFF")
        with self.assertRaises(ValueError):
            flow.report(key,sub["id"],"ownership","pass","reviewer","missing decision")
        flow.report(key,sub["id"],"ownership","pass","reviewer","Shared radial vertices", "extend")
        self.assertEqual(flow.show(key)["status"],"HANDOFF")
        self.assertEqual(flow.recall("radial vertices")["items"][0]["decision"],"extend")
        self.inline(key)
        self.assertNotIn("minecraft_ecosystem_reviewer",flow.show(key)["next"])

    def test_diff_can_suggest_review_when_title_did_not(self):
        review = flow.workbench_ownership.review
        self.assertFalse(review("hammer",self.root,["docs/selection.md"])["required"])
        plan = review("hammer",self.root,["src/main/MiningGeometry.java"])
        self.assertEqual(plan["recommendation"],"local")
        self.assertFalse(plan["required"])
        self.assertTrue(plan["advisory"])
        flow.analysis.regress.return_value = {"ownership":plan}
        self.inline(self.key)
        self.assertNotIn("minecraft_ecosystem_reviewer",flow.show(self.key)["next"])
        snapshot = review("hammer",self.root,["gradle/toolkit/sources/input/Key.java"])
        self.assertIn("input",snapshot["modules"])

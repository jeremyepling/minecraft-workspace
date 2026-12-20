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
        path = Path(tmp.name)
        self.enterContext(patch.multiple(wb, HOME=path, DATA=path, DB=path / "db"))
        self.enterContext(patch.dict(os.environ, {k:v for k,v in os.environ.items() if not k.startswith("GIT_")},
                                     clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.root = path / "mod"
        self.root.mkdir()
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.root),*args],text=True).strip()
        git("init","-q","-b","main")
        git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","--allow-empty","--no-gpg-sign","-qm","test")
        self.spec = dict(kind="parity",mod="hammer",branch="main",scope="Full",offline=False,targets=["26.3-fabric"],
                         revision=git("rev-parse","HEAD"),dirty=None,checkout=str(self.root),resources=[])
        self.enterContext(patch.object(queue,"build_spec",return_value=self.spec))
        self.enterContext(patch.object(flow.analysis,"regress",return_value={"checks":["control"]}))
        self.key = flow.start("hammer","main","Full","Transfer","Stone survives","owner")["id"]

    def test_pinned_submission_invalidation_and_handoff(self):
        key = self.key
        self.assertEqual(flow.show(key)["status"],"IMPLEMENT")
        sub = flow.submit(key)
        with self.assertRaisesRegex(ValueError,"active attempt"):
            flow.submit(key)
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
            flow.submit(key)

    def test_reuse_demands_same_revision_and_resets_attestations(self):
        with wb.database() as con:
            for key,changes in (("old",dict(revision="b"*40)),("dirty",dict(dirty=True)),("scope",dict(scope="Iterate")),
                                ("other",dict(mod="frenchies")),("match",{})):
                wb.append(con,"parity",wb.now(),dict(self.spec, **changes),key)
                wb.append(con,"finish",wb.now(),dict(outcome="PASS",counts={"26.3-fabric":4}),"end-"+key)
        for bad in ("old","dirty","scope","other","absent"):
            with self.assertRaises(ValueError):
                flow.submit(self.key,bad)
        sub = flow.submit(self.key,"match")
        flow.report(self.key,sub["id"],"review","pass","agent","reviewed")
        self.assertIsNone(flow.submit(self.key,"match")["queueId"])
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
        with self.assertRaises(ValueError):
            mcp.call("minecraft_recall",dict(offset=-1))

    def test_dirty_source_and_unsafe_new_branch_rejected(self):
        self.spec["dirty"]="changed"
        with self.assertRaises(ValueError):
            flow.submit(self.key)
        with self.assertRaises(ValueError):
            flow.start("hammer","feature/../../other","Full","Title","Check","Owner",True)

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import workbench_dashboard as ui
import workbench_deploy as deploy


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.files = ui.sources()
        self.page = ui.render(self.files, "hosted")
        self.digest = ui.build_id(self.page)
        self.tip = "a"*40

    def test_task_uses_selected_runtime_outside_terminal(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(deploy.shutil, "which", return_value=None), \
                patch.object(Path, "home", return_value=Path(tmp)):
            marker = Path(tmp) / ".cache/codex-runtimes/codex-primary-runtime/selected-framework"
            marker.parent.mkdir(parents=True)
            marker.write_text(str(Path(tmp)/"current"), encoding="utf8")
            with self.assertRaises(FileNotFoundError):
                deploy.node_runtime()
            exe = Path(tmp) / "current/dependencies/node/bin/node.exe"
            exe.parent.mkdir(parents=True)
            exe.touch()
            self.assertEqual(deploy.node_runtime(), str(exe))

    def test_projection_and_shared_changes(self):
        local = ui.local()
        self.assertIn("data.reports", local)
        self.assertIn("renderMap(list,q)",local)
        self.assertIn("renderMap(list,q)",self.page)
        self.assertNotIn("/*@",local+self.page)
        self.assertNotIn("b.checkout",self.page)
        self.assertNotIn("data.reports",self.page)
        self.assertNotIn("file:",self.page)
        files = self.files.copy()
        files["view.html"] = files["view.html"].replace("Local workspace","Local Workbench")
        self.assertEqual(self.page, ui.render(files,"hosted"))
        files["map.css"] += "\n.netCard {color:inherit}"
        self.assertNotEqual(self.page, ui.render(files,"hosted"))
        self.assertIn("color:inherit",ui.render(files,"local"))

    def test_unchanged_main_never_uploads_or_runs_checks(self):
        with patch.object(deploy,"main_tip",return_value=self.tip), patch.object(deploy,"files_at",return_value=self.files), \
                patch.object(deploy,"remote",return_value=dict(id=1,state="live",build=self.digest)) as remote, \
                patch.object(deploy,"validate") as validate, patch.object(deploy,"record") as record:
            deploy.reconcile()
            remote.assert_called_once_with("/version")
            validate.assert_not_called()
            self.assertEqual(record.call_args.args,("verified",))

    def test_advanced_main_cannot_publish_an_older_candidate(self):
        with patch.object(deploy,"main_tip",return_value="b"*40), patch.object(deploy,"remote") as remote:
            with self.assertRaisesRegex(ValueError,"advanced"):
                deploy.promote(self.tip,self.page,dict(id=1))
            remote.assert_not_called()

    def test_bad_hosted_readback_rolls_back(self):
        with patch.object(deploy,"main_tip",return_value=self.tip), patch.object(deploy,"remote",side_effect=[
                dict(id=2),dict(id=2,revision=self.tip,build=self.digest),"<html>bad</html>",dict(id=2)]) as remote:
            with self.assertRaises(ValueError):
                deploy.promote(self.tip,self.page,dict(id=1))
            self.assertEqual(remote.call_args.args[1],dict(action="rollback",id=2,revision=self.tip))

    def test_edge_loader_must_follow_the_whole_document(self):
        page = self.page.replace("/*BUILD*/",self.digest).replace("/*DELIVERY*/","[]").replace("/*DATA*/","{}")
        loader = "<script>(function(){const asset='/cdn-cgi/example';})();</script>"
        deploy.verify_page(page+loader,self.page,self.digest)
        for bad in (page+"extra", page+loader+loader, page+"<script>other()</script>",
                    page.replace("</html>",loader+"</html>"), page.replace("Map","Other")+loader):
            with self.assertRaises(ValueError):
                deploy.verify_page(bad,self.page,self.digest)

    def test_confirm_only_after_full_readback(self):
        page = self.page.replace("/*BUILD*/",self.digest).replace("/*DELIVERY*/","[]")
        page = page.replace("/*DATA*/",json.dumps(dict(features=[],title="{};")))
        live = dict(id=2,revision=self.tip,build=self.digest,state="live")
        with patch.object(deploy,"main_tip",return_value=self.tip), patch.object(deploy,"remote",side_effect=[
                dict(id=2),live,page,dict(id=2),live]) as remote:
            self.assertEqual(deploy.promote(self.tip,self.page,dict(id=1)),live)
            self.assertEqual(remote.call_args_list[3].args[1]["action"],"confirm")

    def test_rollback_does_not_loop(self):
        state=dict(build="older",history=[dict(revision=self.tip,state="rollback")])
        with patch.object(deploy,"main_tip",return_value=self.tip), patch.object(deploy,"files_at",return_value=self.files), \
                patch.object(deploy,"remote",return_value=state), patch.object(deploy,"record") as record, \
                patch.object(deploy,"validate") as check:
            deploy.reconcile()
            check.assert_not_called()
            self.assertEqual(record.call_args.args,("rollback",))

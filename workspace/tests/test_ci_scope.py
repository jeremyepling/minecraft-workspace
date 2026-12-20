"""Exercise the hosted main-push decision without credentials or a GitHub run."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/ci_scope"))
import merged_tree as ci


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.repo = "jeremyepling/hammer"
        self.before, self.head, self.after, self.tested, self.tree = [c * 40 for c in "abcde"]
        self.event = dict(ref="refs/heads/main", before=self.before, after=self.after)
        self.workflow = self.repo + "/.github/workflows/build.yml@refs/heads/main"
        self.pr = dict(merged_at="today", number=42, base=dict(ref="main"),
                       head=dict(sha=self.head, repo=dict(full_name=self.repo)), merge_commit_sha=self.after)
        self.run = dict(id=123, head_sha=self.head, event="pull_request", status="completed", conclusion="success",
                        head_repository=dict(full_name=self.repo), display_title="Full PR #42 "+self.tested)
        self.merge = dict(tree=dict(sha=self.tree), parents=[dict(sha=self.before),dict(sha=self.head)])
        self.landed = dict(tree=dict(sha=self.tree))
        self.data = {f"commits/{self.after}/pulls": [self.pr],
                     f"actions/workflows/build.yml/runs?event=pull_request&head_sha={self.head}":
                         dict(workflow_runs=[self.run]),
                     f"git/commits/{self.tested}": self.merge, f"git/commits/{self.after}": self.landed}

    def checked(self):
        return ci.verified_run(self.event, self.repo, self.workflow,
                               lambda p: self.data[p.removeprefix("repos/"+self.repo+"/")])

    def test_success_requires_same_tree_and_base(self):
        self.assertEqual(self.checked(), 123)
        self.landed["tree"]["sha"] = "f"*40
        self.assertIsNone(self.checked())
        self.landed["tree"]["sha"] = self.tree
        self.merge["parents"][0]["sha"] = self.head
        self.assertIsNone(self.checked())

    def test_newer_failed_run_cannot_fall_back_to_success(self):
        for row in self.data.values():
            if "workflow_runs" in row:
                row["workflow_runs"].append(dict(self.run,id=124,conclusion="failure"))
        self.assertIsNone(self.checked())

    def test_draft_incomplete_fork_and_non_matching_checks(self):
        for field, value in (("status","in_progress"), ("conclusion","cancelled"), ("conclusion","skipped"),
                             ("display_title","Draft PR #42 "+self.tested), ("display_title","Full PR #24 "+self.tested),
                             ("event","push"), ("head_sha",self.before), ("head_repository",dict(full_name="fork/mod"))):
            with self.subTest(field=field), patch.dict(self.run,{field:value}):
                self.assertIsNone(self.checked())
        with patch.dict(self.pr,head=dict(sha=self.head,repo=dict(full_name="fork/mod"))):
            self.assertIsNone(self.checked())

    def test_direct_push_and_unrelated_branch(self):
        with patch.dict(self.pr,merge_commit_sha=self.before):
            self.assertIsNone(self.checked())
        for change in (dict(created=True),dict(deleted=True),dict(forced=True),dict(ref="refs/tags/v1")):
            with patch.dict(self.event, change):
                self.assertIsNone(self.checked())
        self.data[f"commits/{self.after}/pulls"] = []
        self.assertIsNone(self.checked())

    def test_no_cross_workflow_reuse(self):
        api = Mock(side_effect=[[self.pr],dict(workflow_runs=[])])
        workflow = self.workflow.replace("build.yml","providers.yml")
        self.assertIsNone(ci.verified_run(self.event,self.repo,workflow,api))
        self.assertIn("/workflows/providers.yml/",api.call_args.args[0])

    def test_failure_or_manual_retry_runs_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            event, output = Path(tmp)/"event.json", Path(tmp)/"out"
            event.write_text(json.dumps(self.event))
            env = dict(GITHUB_EVENT_NAME="push", GITHUB_RUN_ATTEMPT="1", GITHUB_SHA=self.after,
                       GITHUB_OUTPUT=str(output), GITHUB_REPOSITORY=self.repo, GITHUB_WORKFLOW_REF=self.workflow,
                       GITHUB_EVENT_PATH=str(event))
            with patch.dict(os.environ,env), patch.object(ci,"verified_run",side_effect=subprocess.TimeoutExpired("gh",12)) as lookup:
                ci.main()
                os.environ["GITHUB_RUN_ATTEMPT"] = "2"
                ci.main()
                lookup.assert_called_once()
            self.assertEqual(output.read_text().splitlines(), ["verified=false","verified=false"])

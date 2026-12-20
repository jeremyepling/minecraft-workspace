import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"skills/minecraft-release-maintenance/scripts"))
sys.path.insert(0, str(ROOT/"tools"))
import patch_policy as policy
import workbench as wb
import workbench_maintenance as maintenance
import ecosystem


def release(game, date, kind="release"):
    return dict(id=game, releaseTime=date+"T15:00:00Z", type=kind)


class PatchTests(unittest.TestCase):
    def test_numeric_stables_previews_and_legacy(self):
        entries = [release("26.4.9","2026-10-30"), release("26.4.11-rc-1","2026-12-10","snapshot"),
                   release("26.4.10","2026-11-05"), release("26.4","2026-10-01"),
                   release("26.4.11","2027-01-01"), release("26.3","2026-09-01"),
                   release("1.21.1","2024-08-08"), release("1.21.11","2025-12-09"),
                   release("27.1-snapshot-1","2026-12-11","snapshot")]
        chosen, old = policy.policy(entries, {"1.21","26.3","26.4"}, policy.instant("2026-12-20T12:00:00Z"))
        self.assertEqual([r["game"] for r in chosen],
                         ["1.21.1","26.3","26.4.10","26.4.11-rc-1","27.1-snapshot-1"])
        self.assertEqual(set(old), {"26.4","26.4.9"})
        self.assertEqual(old["26.4"]["replacement"], "26.4.9")
        self.assertEqual(old["26.4"]["removeAfter"], "2026-11-30T15:00:00+00:00")
        self.assertEqual(old["26.4"]["latest"], "26.4.10")

    def test_month_clamps_and_time_zone(self):
        for initial, expected in (("2026-12-17", "2027-01-17"), ("2028-01-31","2028-02-29"),
                                  ("2027-01-31","2027-02-28"), ("2026-08-31","2026-09-30")):
            self.assertEqual(policy.next_month(policy.instant(initial+"T10:00:00-05:00")).isoformat(),
                             expected+"T15:00:00+00:00")

    def test_preview_alone_does_not_retire_stable(self):
        chosen, old = policy.policy([release("26.4","2026-12-08"),
                    release("26.4.1-pre-1","2026-12-10","snapshot")], {"26.4"},
                    policy.instant("2026-12-15T00:00:00Z"))
        self.assertEqual([r["game"] for r in chosen], ["26.4","26.4.1-pre-1"])
        self.assertFalse(old)

    def test_parity_rejects_duplicate_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            issues = ecosystem.parity_issues(Path(directory), [], ["26.4","26.4.1"])
            self.assertIn("multiple stable patches for 26.4: 26.4, 26.4.1", issues)

    def test_reminder_only_after_deadline(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root/"hammer/main/retired-targets/26.4/retirement.json"
            receipt.parent.mkdir(parents=True)
            data = dict(coverage=[dict(mod="hammer",revision="a"*40,builds={},targets=[],twoPlayerGameTest="PASS")],
                        queue=[], explorations=[], restarts=[], benchmarks=[], baselines=[], regressions=[])
            with patch.object(wb, "HOME", root/"workspace"):
                for year, due in [(2099,False),(2000,True)]:
                    receipt.write_text(json.dumps(dict(removeAfter=f"{year}-01-17T14:36:40+00:00")))
                    self.assertEqual(any("Remove retired" in r["title"] for r in maintenance.rank(data)), due)


class RetirementTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                                if not k.startswith("GIT_")}, clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.git("init","-q","-b","feature/patch")
        ids = [game+"-"+loader for game in ("26.3","26.4","26.4.1") for loader in policy.LOADERS]
        for name in ids:
            target = self.repo / "versions" / name
            target.mkdir(parents=True)
            (target/"gradle.properties").write_text("minecraft_version="+name.rsplit("-",1)[0])
        (self.repo/".github").mkdir()
        (self.repo/".github/mod-ci.json").write_text(json.dumps(dict(targets=[dict(id=k) for k in ids])))
        (self.repo/".github/mod-publishing.json").write_text(json.dumps(dict(dependencies=dict.fromkeys(ids,{}))))
        (self.repo/".gitignore").write_text("saves/\n")
        self.save = self.repo/"versions/26.4-fabric/saves/example"
        self.save.parent.mkdir()
        self.save.write_text("user world")
        self.commit()
        self.entries = [release("26.3","2026-09-01"),release("26.4","2026-12-08"),release("26.4.1","2026-12-17")]

    def git(self, *args):
        subprocess.run(["git", "-c","user.name=Test","-c","user.email=test@example.invalid",*args],
                       check=True, cwd=self.repo)

    def commit(self):
        self.git("add","-A")
        self.git("commit","-qm","test","--no-gpg-sign")

    def apply(self, when):
        return policy.apply(self.repo, policy.policy(self.entries, {"26.4"}, policy.instant(when))[1])

    def test_inactive_from_release_then_cleanup_exactly_one_month_later(self):
        self.assertEqual(self.apply("2026-12-17T14:59:59Z")["disabled"], [])
        self.assertEqual(self.apply("2026-12-17T15:00:00Z")["disabled"], ["26.4-fabric","26.4-neoforge"])
        self.assertEqual(ecosystem.parity_issues(self.repo, policy.targets(self.repo), ["26.3","26.4.1"]), [])
        self.commit()
        self.assertEqual(self.apply("2027-01-17T14:59:59Z")["removedFiles"], 0)
        self.assertEqual(self.apply("2027-01-17T15:00:00Z")["removedFiles"], 3)
        self.assertEqual(self.save.read_text(), "user world")
        self.commit()
        self.assertEqual(self.apply("2027-01-18T15:00:00Z")["removedFiles"], 0)

    def test_incomplete_loader_pair_and_dirty_files_are_preserved(self):
        (self.repo/"versions/26.4.1-fabric/gradle.properties").unlink()
        with self.assertRaisesRegex(ValueError, "clean feature"):
            self.apply("2026-12-20T15:00:00Z")
        self.commit()
        with self.assertRaisesRegex(ValueError, "both loaders"):
            self.apply("2026-12-20T15:00:00Z")
        self.assertIn("26.4-fabric", policy.targets(self.repo))

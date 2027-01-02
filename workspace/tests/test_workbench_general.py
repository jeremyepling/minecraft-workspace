import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_general as board
import workbench_site as site
import workbench_dashboard as ui


class GeneralProjects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "example"
        self.register = self.root / "projects.json"
        self.register.write_text(json.dumps(dict(projects=[
            dict(key="bench", name="Private sample", root=str(self.repo)),
            dict(key="field", name="Field project")])))

    def test_does_not_require_checkout_or_branch(self):
        board.track(self.root, "field", "test-fit", dict(title="Check clearance", stage="review", ask="Free?"))
        board.track(self.root, "bench", "a", dict(title="First", ref="main"))
        board.track(self.root, "bench", "b", dict(title="Second", ref="main"))
        view = board.snapshot(self.root)
        self.assertTrue(view["projects"][0]["unavailable"])
        self.assertEqual(len(view["features"]), 3)
        self.assertEqual(view["coordinator"]["needsYou"][0]["title"], "Check clearance")
        self.assertEqual(len(view["coordinator"]["ideas"]), 2)
        board.track(self.root, "field", "test-fit", dict(stage="done"))
        self.assertFalse(board.snapshot(self.root)["coordinator"]["needsYou"])
        with self.assertRaises(ValueError):
            board.track(self.root, "bench", "../unrelated", dict(title="Bad key"))
        with self.assertRaises(ValueError):
            board.track(self.root, "bench", "a", dict(thread="javascript:alert(1)"))
        self.assertEqual(len(board.snapshot(self.root)["features"]), 3)

    def test_scoped_read_skips_other_projects_and_git(self):
        board.track(self.root, "field", "fit", dict(title="Visible"))
        board.track(self.root, "bench", "old", dict(title="Hidden"))
        (self.root / "items/bench/old.json").write_text("{")
        with patch.object(board, "inventory") as inspect:
            view = board.snapshot(self.root, only="field")
            self.assertEqual([p["name"] for p in view["projects"]], ["Field project"])
            self.assertEqual([f["title"] for f in view["features"]], ["Visible"])
            self.assertNotIn("bench", json.dumps(view))
            self.assertIn("error", board.snapshot(self.root, only="missing"))
            inspect.assert_not_called()

    def test_current_folder_does_not_expand_to_other_projects(self):
        self.assertEqual(board.current_project(self.root, self.repo / "src"), "bench")
        with self.assertRaises(ValueError):
            board.current_project(self.root, self.repo.parent)

    def test_history_links_are_not_inherited(self):
        history = dict(key="field", name="Example", historyOnly=True, thread="historic")
        self.register.write_text(json.dumps(dict(projects=[history])))
        board.track(self.root, "field", "new", dict(title="New work"))
        view = board.snapshot(self.root)
        self.assertEqual(view["projects"][0]["thread"], "historic")
        self.assertEqual(view["features"][0]["thread"], "")

    def test_local_and_cached_origin(self):
        def git(*args):
            subprocess.run(["git", "-C", self.repo, *args], stdout=subprocess.DEVNULL, check=True)
        self.repo.mkdir()
        git("init", "-b", "main")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-m", "Test")
        git("branch", "other")
        git("update-ref", "refs/remotes/origin/other", "HEAD")
        (self.repo / "new.txt").write_text("untracked")
        main, other = board.snapshot(self.root)["branches"]
        self.assertTrue(main["dirty"])
        self.assertEqual(other["local"], other["origin"])
        self.assertEqual(other["status"], "At base")

    def test_private_data_removed_before_sync_and_network(self):
        local = dict(version=1, asOf="now", features=[], decisions=[], branches=[], releases=[],
                     general=board.snapshot(self.root))
        (self.root / "index.html").write_text("const data = " + json.dumps(local) + ";")
        with patch.object(site, "HOME", self.root), patch("workbench_network.network",
                return_value=dict(observedVersion=1)) as network:
            hosted = site.snapshot()
        self.assertNotIn("general", network.call_args.args[0])
        self.assertNotIn("Private sample", json.dumps(hosted))
        page = ui.render(ui.sources(), "hosted")
        self.assertNotIn("workbench-area", page)
        self.assertNotIn("personalProject", page)

    def test_missing_or_bad_file(self):
        self.register.write_text("{")
        self.assertIn("error", board.snapshot(self.root))
        self.register.unlink()
        self.assertIsNone(board.snapshot(self.root))

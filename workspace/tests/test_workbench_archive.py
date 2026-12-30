"""Real local linked repositories. Only GitHub responses and the clock are simulated."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_archive as archive


class WindowlessArchiveTest(unittest.TestCase):
    def test_scheduled_jobs_keep_nested_tools_off_desktop(self):
        for args in (["archive", "--apply"], ["disk", "--due"]):
            with self.subTest(args=args), patch.object(sys, "executable", str(Path("bin/pythonw.exe"))), \
                    patch.object(sys, "argv", ["tools/workbench.py", *args]), \
                    patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
                    patch.object(subprocess, "run") as run, self.assertRaises(SystemExit) as stop:
                run.return_value.returncode = 3
                wb.cli()
            self.assertEqual(stop.exception.code, 3)
            cmd, = run.call_args.args
            self.assertEqual(cmd, [str(Path("bin/python.exe")), "-B", "tools/workbench.py", *args])
            kw = run.call_args.kwargs
            self.assertEqual(kw["creationflags"], 0x08000000)
            for stream in ("stdin", "stdout", "stderr"):
                self.assertEqual(kw[stream], subprocess.DEVNULL)
            self.assertEqual(kw["env"]["GCM_INTERACTIVE"], "never")
            self.assertEqual(kw["env"]["GH_PROMPT_DISABLED"], "1")

    def test_each_git_inventory_call_and_github_lookup_is_windowless(self):
        main = Path.cwd()
        with patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
                patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b"worktree " + os.fsencode(main) + bytes(1))
            self.assertEqual(archive.disk.worktrees(main), [main])
            archive.command("gh", "api", "example")
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                self.assertEqual(call.kwargs["creationflags"], 0x08000000)
                self.assertEqual(call.kwargs["stdin"], subprocess.DEVNULL)

    def test_foreground_cli_still_returns_output(self):
        with patch.object(sys, "executable", "python.exe"), patch.object(sys, "argv", ["wb", "archive"]), \
                patch.object(wb, "main") as main:
            wb.cli()
            main.assert_called_once_with()


class AutoArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(temp).resolve()
        home = root / "workspace"
        home.mkdir()
        self.data = home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=home, DATA=self.data, DB=self.data / "history.sqlite3"))
        with wb.database():
            pass
        self.main = root / "brine"
        self.tree = root / "brine-worktrees" / "sample"
        self.repo = "jeremyepling/brine"
        self.branch = "feature/sample"
        self.enterContext(patch.object(archive, "projects", return_value=[("brine", self.repo, "brine")]))
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, CODEX_HOME=str(root / "codex"))
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.git(root, "init", "-q", "-b", "main", "brine")
        self.git(self.main, "remote", "add", "origin", "https://github.com/" + self.repo + ".git")
        (self.main / ".gitignore").write_text("local/\n")
        self.git(self.main, "add", ".gitignore")
        self.commit(self.main)
        self.initial = self.git(self.main, "rev-parse", "HEAD")
        self.git(self.main, "worktree", "add", "-b", self.branch, str(self.tree))
        self.commit(self.tree)
        self.tip = self.git(self.tree, "rev-parse", "HEAD")
        self.published = self.tip
        self.pulls = []
        self.enterContext(patch.object(archive, "github", side_effect=self.github))
        self.clock = self.enterContext(patch.object(archive, "time"))
        self.clock.time.return_value = 1000000

    @staticmethod
    def git(path, *args):
        return subprocess.check_output(["git", "-C", str(path), *args], stderr=subprocess.PIPE, text=True).strip()

    def commit(self, path):
        self.git(path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-qm", path.parent.name + path.name)

    def merge(self):
        self.git(self.main, "merge", "--ff-only", self.branch)

    def github(self, repo, endpoint):
        self.assertEqual(repo, self.repo)
        if endpoint.startswith("git/ref/"):
            return {"object": {"sha": self.published}}
        return self.pulls

    def wait(self):
        self.clock.time.return_value += archive.QUIET + 1

    def test_preserves_files_refs_and_receipt(self):
        self.merge()
        save = self.tree / "local/save/level.dat"
        save.parent.mkdir(parents=True)
        save.write_bytes(b"private")
        self.assertEqual(len(archive.run()["pending"]), 1)
        self.assertFalse((self.data / "auto-archive.json").exists())
        self.assertEqual(len(archive.run(True)["pending"]), 1)
        self.wait()
        self.assertEqual(archive.run()["pending"][0]["waitSeconds"], 0)
        self.assertTrue(self.tree.exists())
        result = archive.run(True)
        self.assertEqual(len(result["archived"]), 1, result)
        dest = Path(result["archived"][0]["archive"])
        self.assertEqual((dest / "local/save/level.dat").read_bytes(), b"private")
        self.assertTrue((dest / archive.disk.POINTER).is_file())
        self.assertFalse((dest / ".git").exists())
        self.assertEqual(archive.disk.worktrees(self.main), [self.main])
        self.assertEqual(self.git(self.main, "rev-parse", self.branch), self.tip)
        self.assertEqual(json.loads((self.data / "archived-checkouts.jsonl").read_text())["candidate"]["tip"], self.tip)
        self.assertFalse(archive.run(True)["archived"])

    def test_publication_and_review_required(self):
        self.assertFalse(archive.run(True)["pending"])
        self.merge()
        self.published = self.initial
        self.assertFalse(archive.run(True)["pending"])
        self.published = self.tip
        self.assertTrue(archive.run(True)["pending"])
        self.wait()
        self.pulls = [{"state": "open"}]
        self.assertFalse(archive.run(True)["archived"])
        self.pulls = []
        self.assertTrue(archive.run(True)["pending"])
        self.wait()
        with patch.object(archive, "github", side_effect=ValueError("offline")):
            self.assertFalse(archive.run(True)["archived"])
        self.assertTrue(self.tree.exists())

    def test_interruptions_reset_observation(self):
        self.merge()
        for name in ("changed", ".workbench-keep"):
            self.assertTrue(archive.run(True)["pending"])
            self.wait()
            (self.tree / name).touch()
            self.assertTrue(archive.run(True)["skipped"])
            (self.tree / name).unlink()
        self.assertTrue(archive.run(True)["pending"])
        self.wait()
        self.git(self.main, "worktree", "lock", str(self.tree))
        self.assertTrue(archive.run(True)["skipped"])
        self.git(self.main, "worktree", "unlock", str(self.tree))
        self.assertTrue(archive.run(True)["pending"])
        self.wait()
        self.commit(self.tree)
        self.merge()
        self.published = self.git(self.tree, "rev-parse", "HEAD")
        self.assertTrue(archive.run(True)["pending"])
        self.assertTrue(self.tree.exists())

    def test_fresh_branch_active_feature_queue_and_pause(self):
        self.merge()
        self.git(self.main, "worktree", "add", "-b", "feature/new", str(self.tree.parent / "new"))
        with wb.database() as con:
            wb.append(con, "feature", wb.now(), dict(mod="brine", branch=self.branch, stage="review"))
        self.assertEqual(len(archive.run(True)["skipped"]), 2)
        with wb.database() as con:
            wb.append(con, "feature", wb.now(), dict(mod="brine", branch=self.branch, stage="done", tip=self.tip))
            con.execute("INSERT INTO queue VALUES ('q', 'RUNNING', ?)",
                        (json.dumps(dict(spec=dict(checkout=str(self.tree)))),))
        self.assertEqual(len(archive.run(True)["skipped"]), 2)
        with wb.database() as con:
            con.execute("UPDATE queue SET state='PASS'")
        self.assertEqual(len(archive.run(True)["pending"]), 1)
        self.wait()
        (self.data / archive.PAUSE).touch()
        self.assertIn("paused", archive.run(True)["skipped"])
        self.assertTrue(self.tree.exists())

    def test_failed_unregister_restores_worktree(self):
        self.merge()
        archive.run(True)
        self.wait()
        original = archive.git

        def fail_remove(path, *args):
            if args[:2] == ("worktree", "remove"):
                raise OSError("in use")
            return original(path, *args)

        with patch.object(archive, "git", side_effect=fail_remove):
            self.assertTrue(archive.run(True)["errors"])
        self.assertEqual(self.git(self.tree, "rev-parse", "HEAD"), self.tip)
        self.assertTrue((self.tree / ".git").is_file())

    def test_exact_squash_and_open_upstream(self):
        self.pulls = [dict(state="closed", merged_at="now", base=dict(ref="main"),
                           head=dict(ref=self.branch, sha=self.initial, repo=dict(full_name=self.repo)),
                           merge_commit_sha=self.initial)]
        self.assertFalse(archive.run()["pending"])
        self.pulls[0]["head"]["sha"] = self.tip
        self.assertEqual(archive.run()["pending"][0]["candidate"]["landed"], self.initial)
        with patch.object(archive, "github", side_effect=[[], [{"state": "open"}]]):
            self.assertTrue(archive.review("jeremyepling/wands", self.branch, self.tip)[0])

    def test_workbench_checkout_lock_and_default_start(self):
        self.merge()
        with wb.database() as con:
            wb.append(con, "feature", wb.now(), dict(mod="brine", branch=self.branch, title=self.branch,
                                                    stage="active", tasks=[]))
        row = archive.run(True)["pending"][0]
        self.wait()
        admin = self.git(self.tree, "rev-parse", "--absolute-git-dir").lower()
        hashed = archive.hashlib.sha256(admin.encode()).hexdigest().upper()
        with archive.exclusive(wb.HOME / ".locks" / ("checkout-" + hashed)) as owner:
            self.assertTrue(owner)
            self.assertTrue(archive.run(True)["skipped"])
        self.assertEqual(archive.run(True)["pending"][0]["candidate"], row["candidate"])
        self.wait()
        self.assertTrue(archive.run(True)["archived"])
        with wb.database(readonly=True) as con:
            event = next(wb.rows(con, "feature"))
            self.assertEqual((event["stage"], event["tip"]), ("done", self.tip))

    def test_recheck_after_network_and_archive_collision(self):
        self.merge()
        archive.run(True)
        self.wait()

        def publish(*args):
            (self.tree / "new-work").touch()
            return self.tip

        with patch.object(archive, "published", side_effect=publish):
            self.assertTrue(archive.run(True)["skipped"])
        (self.tree / "new-work").unlink()
        dest = self.tree.parent / "archive" / ("sample-" + self.tip[:10])
        dest.mkdir(parents=True)
        archive.run(True)
        self.wait()
        self.assertTrue(archive.run(True)["skipped"])
        self.assertTrue(self.tree.exists())
        self.assertEqual(list(dest.iterdir()), [])

    def test_codex_detached_commit_and_protected_snapshot(self):
        linked = Path(os.environ["CODEX_HOME"]) / "worktrees/paint/brine"
        self.git(self.main, "worktree", "add", "--detach", str(linked), "HEAD")
        self.assertFalse(archive.run()["pending"])
        self.commit(linked)
        self.published = self.git(linked, "rev-parse", "HEAD")
        self.git(self.main, "merge", "--ff-only", self.published)
        self.assertEqual(archive.run(True)["pending"][0]["candidate"]["path"], str(linked))
        self.wait()
        self.assertTrue(archive.run(True)["archived"])
        self.assertTrue(self.tree.exists())

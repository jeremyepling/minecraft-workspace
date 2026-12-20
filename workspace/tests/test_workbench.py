import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import workbench as wb
import workbench_mcp as mcp


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "workspace"
        (self.home / "tools").mkdir(parents=True)
        for path in ["ecosystem.json", "tools/workbench.html", "tools/workbench.py",
                     "tools/workbench_mcp.py", "tools/ecosystem.py", "worlds/field-day.json"]:
            (self.home / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(WORKSPACE / path, self.home / path)
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        self.projects, self.contracts = wb.catalog()

    def test_feature_decisions_survive_refresh_and_reuse(self):
        wb.track("hammer", "feature/input", title="Wheel", scope="Iterate", owner="tester")
        wb.track("hammer", "feature/input", stage="decision", note="</script><script>bad()")
        wb.dashboard()
        self.assertNotIn("</script><script>bad()", (wb.DATA / "index.html").read_text(encoding="utf8"))
        data = wb.snapshot()
        self.assertEqual(len(data["decisions"]), 2)
        self.assertEqual(data["features"][0]["scope"], "Iterate")
        self.assertEqual(data["features"][0]["stage"], "decision")
        wb.track("hammer", "feature/input", stage="done")
        wb.track("hammer", "feature/input", stage="active")
        self.assertEqual(wb.snapshot()["features"][0]["owner"], "")

    def test_import_is_idempotent_and_archives_are_separate(self):
        folder = self.home / "evidence/hammer"
        folder.mkdir(parents=True)
        report = folder / "cases.xml"
        report.write_text('<testsuite><testcase name="x"><error/></testcase>'
                          '<testcase name="y"><skipped/></testcase></testsuite>')
        (folder / "broken.xml").write_text("<bad")
        source = self.home / ".tmp/ecosystem/26.3-fabric"
        source.mkdir(parents=True)
        (source / "a.json").write_text(json.dumps(dict(check="build-hammer", status="FAIL",
            completed=wb.now(), revisions={"hammer": "abc"}, definition="a")))
        for _ in range(2):
            result = wb.dashboard()
            self.assertEqual(len(result["warnings"]), 1)
            self.assertEqual(result["reports"], 1)
            self.assertEqual(result["receipts"], 1)
        first = wb.snapshot()["reports"][0]
        self.assertEqual((first["failures"], first["skipped"]), (["x"], 1))
        report.write_text("<testsuite><testcase/></testsuite>")
        self.assertEqual(wb.dashboard()["reports"], 2)
        self.assertEqual(wb.snapshot()["jobs"], [])

    def test_current_check_requires_matching_inputs_and_preserves_failure(self):
        mod = "hammer"
        self.projects[mod]["targets"] = ["26.3-fabric"]
        _, definition = wb.ecosystem.scenario_inputs(self.contracts, "build-hammer")
        for status in ("FAIL", "PASS"):
            wb.record_check("26.3-fabric", dict(check="build-hammer", status=status, definition=definition,
                            completed=wb.now(), revisions={mod: "abc"}))
        with wb.database(True) as con:
            receipts = list(wb.rows(con, "ecosystem"))
            self.assertEqual([r["status"] for r in receipts], ["PASS", "FAIL"])
            with self.assertRaises(sqlite3.OperationalError):
                wb.append(con, "feature", wb.now(), {})
        for sha, expected in (("abc", "PASS"), ("abc+dirty", "STALE"), ("def", "STALE"), (None, "UNKNOWN")):
            matrix = list(wb.matrix(self.projects, self.contracts, {mod: sha}, receipts))
            self.assertEqual(next(c["status"] for c in matrix if c["check"] == "build-hammer"), expected)

    def test_parity_keeps_partial_failed_and_dirty_runs(self):
        root = self.home.parent / "checkout"
        root.mkdir()
        (root / "gradle.properties").write_text("mod_id=hammer")
        with patch.object(wb.ecosystem, "git", side_effect=["main", "abc", "", "abc", "",
                                                            "main", "abc", "", "abc", "dirty",
                                                            "main", "abc", ""]):
            key = wb.begin(root, "Iterate", ["26.3-fabric"])
            wb.finish(key, "FAIL", {})
            key = wb.begin(root, "Iterate", ["26.3-fabric"])
            wb.finish(key, "PASS", {"26.3-fabric": 8})
            wb.begin(root, "Iterate", ["26.3-fabric"])
        jobs = wb.snapshot()["jobs"]
        self.assertEqual([j["outcome"] for j in jobs], ["OPEN", "PASS", "FAIL"])
        self.assertTrue(jobs[1]["local"])
        self.assertEqual(jobs[1]["counts"]["26.3-fabric"], 8)

    def test_zero_or_missing_cases_cannot_pass(self):
        with wb.database() as con:
            wb.append(con, "parity", wb.now(), dict(checkout=str(self.home), targets=["x"], revision="a"), "a")
        with patch.object(wb.ecosystem, "git", return_value="a"):
            for counts in ({}, {"x": 0}, {"x": 1, "z": 2}):
                with self.assertRaises(ValueError):
                    wb.finish("a", "PASS", counts)

    def test_mcp_stdio_and_invalid_requests(self):
        wb.track("hammer", "feature/test", stage="review")
        calls = [("initialize", {"protocolVersion": "2025-06-18"}), ("notifications/initialized", {}),
                 ("tools/list", {}), ("tools/call", dict(name="minecraft_features")),
                 ("tools/call", dict(name="minecraft_history", arguments={"kind": "decisions"})),
                 ("tools/call", dict(name="minecraft_features", arguments={"command": "test"})),
                 ("tools/call", dict(name="run")), ("ping", {})]
        messages = [dict(jsonrpc="2.0", method=m, params=p, **({} if i == 1 else {"id": i}))
                    for i, (m, p) in enumerate(calls)]
        result = subprocess.run([sys.executable, "-B", str(self.home / "tools/workbench.py"), "mcp"],
                                input="\n".join(map(json.dumps, messages)) + "\n", text=True,
                                capture_output=True, check=True, timeout=15)
        replies = {r["id"]: r["result"] for r in map(json.loads, result.stdout.splitlines())}
        self.assertNotIn(1, replies)
        self.assertEqual(replies[0]["protocolVersion"], "2025-06-18")
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in replies[2]["tools"]))
        self.assertEqual(json.loads(replies[3]["content"][0]["text"])[0]["stage"], "review")
        self.assertEqual(json.loads(replies[4]["content"][0]["text"])["total"], 1)
        self.assertTrue(replies[5]["isError"] and replies[6]["isError"])
        self.assertEqual(replies[7], {})

    @unittest.skipUnless(shutil.which("pwsh") and shutil.which("git"), "Requires PowerShell and Git")
    def test_feature_start_and_retirement_write_history(self):
        # Keep the disposable repo independent of injected Git settings and worktree paths.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for path in ("Feature.ps1", "checkout-guide.txt"):
            shutil.copyfile(WORKSPACE / path, self.home / path)
        root = self.home.parent / "hammer/main"
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True, env=env)
        (root / ".gitignore").write_text("AGENTS.override.md\n")
        subprocess.run(["git", "add", ".gitignore"], cwd=root, check=True, env=env)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "--no-gpg-sign", "-qm", "fixture"], cwd=root, check=True, env=env)
        for action, stage in (("Start", "active"), ("Retire", "done")):
            result = subprocess.run(["pwsh", "-NoProfile", "-File", "Feature.ps1", action, "hammer", "test"],
                                    cwd=self.home, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            with wb.database(True) as con:
                self.assertEqual(next(wb.rows(con, "feature"))["stage"], stage)

    def test_plan_is_read_only(self):
        folder = self.home.parent / "hammer/main"
        for game in wb.ecosystem.supported_games():
            for loader in ("fabric", "neoforge"):
                props = folder / "versions" / f"{game}-{loader}" / "gradle.properties"
                props.parent.mkdir(parents=True)
                props.write_text("minecraft_version=" + game)
        for scope, total in (("Iterate", 3), ("Full", 6 * len(wb.ecosystem.supported_games()))):
            plan = mcp.call("minecraft_plan", dict(mod="hammer", scope=scope))
            self.assertEqual(len(plan["tasks"]), total)
            self.assertIn("shared-wheels", plan["candidate_scenarios"])
        self.assertFalse(wb.DB.exists())
        with self.assertRaises(ValueError):
            mcp.call("minecraft_plan", dict(mod="../other"))


if __name__ == "__main__":
    unittest.main()

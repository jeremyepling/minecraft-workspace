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
import workbench_analysis as analysis


class WorkbenchTest(unittest.TestCase):
    def test_retired_site_features_stay_with_workbench(self):
        with wb.database() as con:
            wb.append(con, "feature", wb.now(), {"mod":"workbench-private-site","branch":"feature/map"}, "old")
            event = next(wb.rows(con,"feature"))
            self.assertEqual((event["id"],event["mod"]), ("old","minecraft-workspace"))

    def test_atlas_history_keeps_event_identity(self):
        with wb.database() as con:
            wb.append(con, "feature", wb.now(), {"mod":"factory-field-guide","branch":"feature/sample"}, "old")
            event = next(wb.rows(con,"feature"))
            self.assertEqual((event["id"],event["mod"]), ("old","quest-atlas"))
            self.assertIn("factory-field-guide", con.execute("SELECT detail FROM events WHERE id='old'").fetchone()[0])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "workspace"
        (self.home / "tools").mkdir(parents=True)
        for path in ["ecosystem.json", "dashboard/worker/view.html", "dashboard/worker/map.js", "dashboard/worker/map.css", "tools/workbench_dashboard.py", "tools/workbench_network.py", "tools/workbench_delivery.py", "tools/workbench_site.py", "tools/workbench_preview.py", "tools/workbench.py", "tools/workbench_coordinator.py", "tools/workbench_integrations.py",
                     "tools/workbench_general.py", "tools/workbench_notify.py", "tools/workbench_wake.py",
                     "tools/workbench_continue.py",
                     "tools/workbench_private_checkouts.py", "tools/workbench_changes.py", "tools/workbench_storage.py", "tools/workbench_disk.py", "tools/workbench_archive.py",
                     "tools/workbench_java.py", "tools/workbench_survival.py",
                     "tools/playtest/riverside_delivery.py", "tools/playtest/sync_jar.py",
                     "tools/workbench_mcp.py", "tools/workbench_analysis.py", "tools/workbench_ownership.py", "tools/workbench_projects.py", "tools/workbench_queue.py",
                     "tools/workbench_evidence.py", "tools/workbench_recovery.py", "tools/workbench_flow.py", "tools/workbench_regression.py",
                     "tools/workbench_maintenance.py", "tools/workbench_release.py", "tools/workbench_watch.py",
                     "tools/workbench_marketing.py", "tools/workbench_showcase.py", "tools/workbench_dependencies.py",
                     "tools/workbench_production.py", "tools/marketing_library.py",
                     "tools/workbench_campaign.py", "tools/workbench_media_backup.py",
                     "tools/ecosystem.py", "tools/workbench_metrics.py", "worlds/field-day.json", "worlds/practice.json", "tools/practice_plan.py", "tools/playtest/practice.py", "tools/workbench_regressions.py"]:
            (self.home / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(WORKSPACE / path, self.home / path)
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        self.projects, self.contracts = wb.catalog()

    def test_pack_checks_use_both_committed_toolchain_pins(self):
        import workbench_projects as checks
        self.enterContext(patch.dict(os.environ,{k:v for k,v in os.environ.items()
                                                if not k.startswith('GIT_')},clear=True))
        def git(path,*args):
            return subprocess.check_output(['git','-c','user.name=Test','-c','user.email=test@example.org',
                                            *args],cwd=path,text=True).strip()
        pins={}
        for name in ('quest-atlas','modpack-toolkit','riverside'):
            path=self.home.parent/name
            path.mkdir()
            git(path,'init','-q','-b','main')
            if name=='riverside':
                (path/'riverside').mkdir()
                (path/'riverside/pack.json').write_text(json.dumps(dict(game='1.21.1',loader='neoforge')))
                lock=path/'riverside/toolchain.json'
                lock.write_text(json.dumps(pins))
                git(path,'add','riverside')
            git(path,'commit','-q','--allow-empty','-m','pinned')
            if name!='riverside':
                pins[name]=git(path,'rev-parse','HEAD')
                git(path,'commit','-q','--allow-empty','-m','other work')
        spec=checks.spec('riverside','main','Full',path)
        self.assertEqual(spec['guide']['revision'],pins['quest-atlas'])
        self.assertEqual(spec['toolkit']['revision'],pins['modpack-toolkit'])
        previous = dict(pins)
        previous["factory-field-guide"] = previous.pop("quest-atlas")
        lock.write_text(json.dumps(previous))
        git(path,'commit','-qam','archived pack')
        self.assertEqual(checks.spec('riverside','main','Full',path)['guide'], spec['guide'])
        lock.write_text('{}')
        git(path,'commit','-qam','broken pins')
        with self.assertRaisesRegex(ValueError,'pinned revision'):
            checks.spec('riverside','main','Full',path)

    def test_brine_and_riverside_tracking_and_branch_discovery(self):
        self.enterContext(patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                                   if not k.startswith("GIT_")}, clear=True))
        import workbench_archive
        self.assertEqual([k for k, _, _ in workbench_archive.projects()].count("riverside"), 1)
        self.assertEqual(self.projects["riverside"]["kind"], "modpack")
        self.assertFalse(self.projects["riverside"]["profiles"])
        catalog = {r["project"]:r for r in mcp.call("minecraft_projects", {})}
        self.assertEqual(catalog["brine"]["parallel"], "pack-client")
        self.assertEqual(catalog["riverside"]["parallel"], "offline")
        self.assertEqual(catalog["quest-atlas"]["parallel"], "offline")
        self.assertEqual(catalog["modpack-toolkit"]["parallel"], "offline")
        self.assertTrue(catalog["modpack-toolkit"]["checks"])
        self.assertEqual(catalog["wands"]["branch"], "playtest")
        self.assertEqual(catalog["minecraft-toolkit"]["parallel"], "guarded-build")
        self.assertEqual(catalog["minecraft-workspace"]["parallel"], "offline")
        self.assertNotIn("workbench-private-site",catalog)
        with self.assertRaises(ValueError):
            wb.plan("riverside", "Full")
        for key in ("brine", "riverside", "quest-atlas", "modpack-toolkit", "minecraft-workspace"):
            path = self.home.parent / self.projects[key]["checkout"]
            path.mkdir()
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=path, check=True)
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                            "commit", "-q", "--allow-empty", "-m", "base"], cwd=path, check=True)
            subprocess.run(["git", "switch", "-q", "-c", "feature/visible"], cwd=path, check=True)
            wb.track(key, "feature/current", title="Current " + key, tasks=["Check dashboard"])
            items = mcp.call("minecraft_features", {"mod":key})
            self.assertEqual({item["branch"] for item in items}, {"feature/current", "feature/visible"})
        data = wb.snapshot()
        self.assertFalse(any(r["mod"] == "riverside" for r in data["coverage"]))
        self.assertTrue(any(r["mod"] == "riverside" and r["checkout"]
                            for r in wb.branch_inventory(data, self.projects) if r["branch"] == "feature/visible"))
        wb.dashboard()
        page = (wb.DATA / "index.html").read_text(encoding="utf-8")
        for label in ("brine:'Brine'", "riverside:'Riverside'", "Current riverside"):
            self.assertIn(label, page)

    def test_recovery_command_requires_verified_records_and_writes_no_history(self):
        def run(code):
            proc = subprocess.run([sys.executable, "-B", "tools/workbench.py", "recovery-audit"],
                                  cwd=self.home, capture_output=True, text=True)
            self.assertEqual(proc.returncode, code, proc.stderr)
            return json.loads(proc.stdout)
        with wb.database():
            pass
        self.assertFalse(run(1)["verified"])
        file = wb.DATA / "integrations/one/result.json"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"{}")
        import workbench_integrations as checks
        with wb.database() as con:
            wb.append(con, "integration", wb.now(), dict(status="PASS", kind="providers",
                      target="26.3-neoforge", evidence=str(file), sha256=checks.digest(file)))
        original = wb.DB.read_bytes()
        self.assertTrue(run(0)["verified"])
        file.unlink()
        self.assertEqual(run(1)["problems"], {"missing": 1})
        self.assertEqual(wb.DB.read_bytes(), original)

    def test_dashboard_signal_follows_completed_page_and_ignores_late_older_refresh(self):
        with wb.database():
            pass
        first = dict(asOf="2026-12-21T00:00:00+00:00")
        latest = dict(asOf="2026-12-21T00:00:01+00:00")
        page = wb.publish_dashboard("/*DATA*/", first)
        marker = wb.DATA / "version.css"
        original = marker.read_bytes()
        with patch.object(Path, "replace", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                wb.publish_dashboard("/*DATA*/", latest)
        self.assertEqual(marker.read_bytes(), original)
        wb.publish_dashboard("/*DATA*/", latest)
        wb.publish_dashboard("/*DATA*/", first)
        self.assertEqual(json.loads(page.read_text()), latest)
        self.assertEqual(marker.read_text(), ":root{--workbench-version:" + str(latest["version"]) + "}")
        self.assertFalse(list(wb.DATA.glob("*.tmp")))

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

    def test_conversation_plan_promotes_and_resolves_without_losing_history(self):
        key = ("hammer", "feature/input")
        wb.track(*key, stage="planned", title="Wheel", acceptance="Click to select",
                 tasks=["Map inputs", "Check both hands"], ask="Which key?")
        wb.track("frenchies", key[1], stage="done")
        wb.track(*key, stage="active")
        current, = mcp.call("minecraft_features", {})
        self.assertEqual((current["title"], current["stage"], current["ask"]), ("Wheel", "active", "Which key?"))
        self.assertEqual(current["tasks"], ["Map inputs", "Check both hands"])
        wb.track(*key, resolved=True, tasks=["Check both hands"])
        wb.track(*key, stage="review", ask="Try it in survival")
        item = wb.track(*key, resolved=True, clear_tasks=True)
        self.assertEqual((item["stage"], item["tasks"], item["ask"]), ("active", [], ""))
        wb.track(*key, stage="done", note="Shipped")
        self.assertEqual(mcp.call("minecraft_features", {}), [])
        self.assertEqual(len(mcp.call("minecraft_features", {"view":"all"})), 2)
        new = wb.track(*key, stage="planned")
        self.assertEqual((new["acceptance"], new["note"]), ("", ""))
        self.assertIn("Shipped", [r["note"] for r in wb.snapshot()["decisions"]])

    def test_chat_links_follow_feature_lifetime_and_preserve_dates(self):
        key = ("hammer", "feature/test")
        first = "01234567-89ab-7cde-89ab-0123456789ab"
        second = "12345678-abcd-7cde-89ab-0123456789ab"
        with patch.object(wb, "os") as env:
            env.getenv.return_value = first
            self.assertEqual(wb.track(*key, stage="planned")["thread"], first)
            env.getenv.return_value = second
            self.assertEqual(wb.track(*key, stage="active")["thread"], first)
            prior = wb.snapshot()["features"][0]
            wb.track(*key, thread=second)
            data = wb.snapshot()
            self.assertEqual(data["features"][0], dict(prior, thread=second))
            self.assertEqual(len(data["decisions"]), 2)
            self.assertEqual(wb.track(*key, stage="done")["thread"], second)
            env.getenv.return_value = "invalid"
            self.assertEqual(wb.track(*key, stage="active")["thread"], "")
            with self.assertRaises(ValueError):
                wb.track(*key, thread="javascript:alert(1)")
        self.assertEqual(wb.snapshot()["decisions"][1]["thread"], second)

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

    def test_triage_requires_a_matching_executed_case_and_preserves_the_failure(self):
        folder = self.home / "evidence/hammer"
        folder.mkdir(parents=True)
        def archive(name, body):
            path = folder / (name + ".xml")
            path.write_text('<testsuite>' + body + '</testsuite>')
            return wb.read_report(path, "hammer")["digest"]
        red = archive("red", '<testcase name="cut"><failure/></testcase>')
        green = archive("green", '<testcase name="cut"/>')
        bad = [archive("skip", '<testcase name="cut"><skipped/></testcase>'),
               archive("other", '<testcase name="other"/>'),
               archive("duplicate", '<testcase name="cut"/><testcase name="cut"/>'),
               archive("class", '<testcase classname="X" name="cut"/>'), red]
        self.projects["hammer"]["targets"] = ["26.3-fabric"]
        wb.ingest(self.projects)
        def compare(control, change):
            with patch.object(wb, "catalog", return_value=(self.projects, [])), patch.object(wb.ecosystem, "git", return_value="commit"):
                return analysis.compare(red, control, "cut", "26.3-fabric", "a"*40, "b"*40,
                                        "stone remains", "only the initial block was corrected", change)
        for control in bad:
            with self.assertRaises(ValueError):
                compare(control, "fixture")
        self.assertEqual(analysis.triage()["items"][0]["classification"], "unclassified")
        compare(green, "fixture")
        item = mcp.call("minecraft_triage", {"mod":"hammer"})["items"][0]
        self.assertEqual(item["classification"], "reviewed fixture")
        self.assertEqual(item["revision"], "a"*40)
        self.assertTrue(item["comparisons"][0]["control"].endswith(green))
        self.assertTrue(wb.snapshot()["triage"][0]["id"].endswith(red))
        archive("green", '<testcase name="cut" time="2"/>')
        with self.assertRaisesRegex(ValueError, "changed"):
            compare(green, "gameplay")
        with self.assertRaises(ValueError):
            mcp.call("minecraft_triage", {"path":"../other"})

    def test_queue_hints_keep_log_contents_private_and_retries_separate(self):
        job = dict(id="1"*32, state="FAIL", mod="hammer", spec=dict(kind="parity", revision="a",
                   targets=["26.3-fabric"]), queued=wb.now())
        log = wb.DATA / "runs" / job["id"] / "run.log"
        log.parent.mkdir(parents=True)
        log.write_text("requires Java 25 private-example")
        rows = analysis.failures([], [job, dict(job, id="2"*32, state="PASS", retryOf=job["id"])], [], [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["classification"], "environment suspected")
        self.assertNotIn("private-example", json.dumps(rows))
        log.write_text("Baseline stations are ['hammer'], expected ['frenchies']")
        self.assertEqual(analysis.hint(job)[0], "fixture suspected")
        log.write_text("unknown error")
        self.assertEqual(analysis.hint(job)[0], "unknown")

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

    def test_coordinator_keeps_idea_ranking_separate_from_delivery(self):
        hub = "ac1039ab-a53a-4193-8b38-663e676b2d51"
        detail = "4a53eba7-79e7-4da6-a112-1f9c98a473d7"
        wb.coordinator(register=hub, capacity=1)
        def plan(mod, name, **opts):
            wb.track(mod, "feature/"+name, stage="planned", title=name, acceptance="Verify "+name, **opts)
        plan("hammer","first",lane="ready",thread=detail)
        plan("brine","second",lane="ready",priority="high")
        plan("riverside","future",lane="ready",after="hammer:feature/first")
        plan("hammer","rough",priority="high")
        plan("hammer","later",lane="parked")
        board=mcp.call("minecraft_coordinator",{})
        self.assertEqual(board["thread"],hub)
        self.assertEqual(board["suggested"],["brine:feature/second"])
        self.assertEqual({r["title"] for r in board["waiting"]},{"first","future"})
        self.assertEqual(board["ideas"][0]["title"],"rough")
        self.assertEqual(board["parked"][0]["title"],"later")
        wb.track("brine","feature/second",stage="active")
        self.assertEqual(wb.coordinator()["slots"],0)
        wb.track("brine","feature/second",monitoring=True)
        self.assertEqual(wb.coordinator()["slots"],1)
        self.assertEqual(wb.coordinator()["monitoring"][0]["title"],"second")
        wb.track("brine","feature/second",stage="review",ask="Try it")
        board=wb.coordinator()
        self.assertEqual(board["ready"][0]["thread"],detail)
        self.assertEqual(board["needsYou"][0]["ask"],"Try it")
        wb.track("hammer","feature/first",stage="done")
        self.assertEqual(wb.coordinator()["suggested"],["riverside:feature/future"])
        self.assertEqual(wb.coordinator(capacity=2)["thread"],hub)
        with self.assertRaises(ValueError):
            mcp.call("minecraft_coordinator",{"capacity":4})

    def test_coordinator_blocks_unknown_and_cyclic_dependencies_and_live_checks(self):
        with self.assertRaises(ValueError):
            wb.coordinator(register="invalid")
        with self.assertRaises(ValueError):
            wb.track("hammer","feature/invalid",stage="planned",lane="ready")
        wb.track("hammer","feature/a",stage="planned",lane="ready",acceptance="Test",after="brine:feature/b")
        self.assertFalse(wb.coordinator()["suggested"])
        with self.assertRaises(ValueError):
            wb.track("brine","feature/b",stage="planned",after="hammer:feature/a")
        wb.track("hammer","feature/a",after="")
        wb.track("hammer","feature/b",stage="planned",lane="ready",acceptance="Verify")
        bare=dict(mod="brine",branch="feature/unknown",stage="active")
        features=wb.snapshot()["features"]+[bare]
        board=wb.planning.board(features,{},[dict(id="sample",mod="hammer",state="RUNNING")])
        self.assertEqual(len(board["waiting"]),2)
        self.assertEqual(len(board["verify"]),1)
        self.assertEqual(board["slots"],2)
        self.assertEqual(len(wb.planning.board(features,{})["suggested"]),1)
        self.assertEqual(len(wb.snapshot()["features"]),2)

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
        env["USERPROFILE"] = str(self.home.parent)  # Keep the local General register outside this fixture.
        # branch_inventory and track also spawn Git from the Python process.
        self.enterContext(patch.dict(os.environ, env, clear=True))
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
            if action == "Retire":
                # Do not start a background process that outlives this disposable checkout.
                (wb.DATA / "pause-disk-cleanup").touch()
            result = subprocess.run(["pwsh", "-NoProfile", "-File", "Feature.ps1", action, "hammer", "test"],
                                    cwd=self.home, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f'"stage": "{stage}"', (wb.DATA / "index.html").read_text(encoding="utf8"))
            with wb.database(True) as con:
                self.assertEqual(next(wb.rows(con, "feature"))["stage"], stage)
            branch, = wb.branch_inventory(wb.snapshot(), wb.catalog()[0])
            self.assertEqual(branch["status"], "At base" if action == "Start" else "Merged")
            if action == "Start":
                worktree = self.home.parent / "hammer/worktrees/test"
                subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                "commit", "--allow-empty", "--no-gpg-sign", "-qm", "work"],
                               cwd=worktree, check=True, env=env)
                wb.track("hammer", "feature/test", stage="done")
                branch, = wb.branch_inventory(wb.snapshot(), wb.catalog()[0])
                self.assertEqual(branch["status"], "Not merged")
                subprocess.run(["git", "merge", "--ff-only", "feature/test"], cwd=root,
                               check=True, env=env, capture_output=True)
            else:
                self.assertEqual(branch["landed"], branch["tip"])
                self.assertNotIn("local", branch)

    def test_retired_branch_requires_matching_fast_forward_in_current_cycle(self):
        feature = dict(mod="hammer", branch="feature/test", stage="done", stamp="2026-01-01T00:03:00+00:00")
        start = dict(feature, stage="active", stamp="2026-01-01T00:01:00+00:00")
        data = dict(decisions=[feature, start], jobs=[])
        entry = "abc\tmain@{1767225720}\tmerge feature/test: Fast-forward"
        self.assertEqual(wb.historic_merge(data, feature, [entry], {"abc"}), "abc")
        self.assertIsNone(wb.historic_merge(data, feature, [entry], set()))
        self.assertIsNone(wb.historic_merge(data, feature, [entry.replace("5720", "5600")], {"abc"}))
        by_revision = entry.replace("feature/test", "abc")
        self.assertIsNone(wb.historic_merge(data, feature, [by_revision], {"abc"}))
        data["jobs"].append(dict(start, revision="abc", local=False))
        self.assertEqual(wb.historic_merge(data, feature, [by_revision], {"abc"}), "abc")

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

    def test_workshop_performance_rules_use_java_basenames(self):
        import re
        def matches(path, mod="builders-workshop"):
            return {fixture for pattern,_,fixture,_ in analysis.RULES[mod] if re.search(pattern,path,re.I)}
        for source, cases in {
            "MalletMeasure": {"MalletMeasureTest","PreviewBenchmark"},
            "Plan": {"PointHashTest","PreviewBenchmark","SurfaceBenchmark"},
            "SelectionBox": {"SelectionBoxTest","BoxPlaytest","BrushSelectionTest"},
            "SurfaceFinder": {"SurfaceBenchmark","BrushSelectionTest","ExtrusionTest"},
            "OutlineEdges": {"OutlineEdgesTest","PreviewBenchmark"},
            "BrushPackets": {"BrushPacketsTest","BrushPlaytest"},
            "WheelMesh": {"WheelMeshTest"},
        }.items():
            self.assertLessEqual(cases, matches("src/main/java/x/" + source + ".java"))
        self.assertFalse(matches("docs/MalletMeasure.md"))
        self.assertFalse(matches("src/main/java/Plan/Unknown.java"))
        self.assertIn("MiningGeometryTest",matches("src/main/MiningGeometry.java","hammer"))
        self.assertIn("HammerRadialPlaytest",matches("versions/1.21.1/target/RadialButton.java","hammer"))


if __name__ == "__main__":
    unittest.main()

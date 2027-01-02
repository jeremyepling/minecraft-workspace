"""Exercise Workbench's real Git comparison, receipts and local fast-forward in disposable repos."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ecosystem
import workbench as wb
import workbench_changes as changes
import workbench_flow as flow
import workbench_gate as gate
import workbench_policy as policy
import workbench_regressions as regressions
import zipfile
import workbench_integrations as checks
from versioning import bump_patch


def git(path, *args):
    return ecosystem.git(path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                         "-c", "commit.gpgsign=false", *args)


def write(folder, name, text="value"):
    file = folder / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf8")


def commit(folder):
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "test")
    return git(folder, "rev-parse", "HEAD")


class ChangeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home = self.root / "workspace"
        data = home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=home, DATA=data, DB=data / "db"))
        self.enterContext(patch.dict(os.environ, {k:v for k,v in os.environ.items() if not k.startswith("GIT_")},
                                     clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        write(home, "ecosystem.json", (ROOT / "ecosystem.json").read_text(encoding="utf-8-sig"))
        self.projects, self.contracts = wb.catalog()
        self.branch = "feature/change"
        self.feature = self.root / "candidate"
        self.targets = [game+"-"+loader for game in ecosystem.supported_games() for loader in ("fabric","neoforge")]

    def repo(self, mod):
        project = self.projects[mod]
        folder = self.root / project["checkout"]
        folder.mkdir(parents=True)
        git(folder, "init", "-qb", "main")
        git(folder, "config", "user.name", "Test")
        git(folder, "config", "user.email", "test@example.invalid")
        write(folder, "gradle.properties", "mod_id=" + project["modId"] + "\nmod_version=0.0.1\n")
        for target in self.targets:
            write(folder, f"versions/{target}/gradle.properties", "minecraft_version="+target.rsplit("-",1)[0])
        commit(folder)
        return folder

    def start(self, mod):
        self.mod = mod
        self.main = self.repo(mod)
        self.before = git(self.main, "rev-parse", "HEAD")
        git(self.main, "worktree", "add", "-qb", self.branch, str(self.feature))

    def select(self):
        spec = dict(mod=self.mod, targets=self.targets, revision=commit(self.feature), checkout=self.feature)
        return changes.affected(spec, self.before, self.contracts)

    def test_delivery_plan_keeps_every_provider_and_reports_missed_failure(self):
        self.start("frenchies")
        write(self.feature, "scripts/test_delivery_multiplayer.ps1")
        write(self.feature, "scripts/test_dev_world.ps1")
        self.select()
        def report(*args, **kwargs):
            return [dict(suite=name, target=target, status="PENDING")
                    for name in ("frenchies-providers", "mining-light", "mining-light-sodium")
                    for target in self.targets]
        def run(rows, *args):
            for row in rows:
                row.update(status="PASS")
            next(r for r in rows if r["suite"] == "frenchies-providers").update(status="FAIL", id="failure")
        with patch.object(changes.checks, "report", side_effect=report), patch.object(
                changes.checks, "run_ready", side_effect=run):
            result = changes.change(self.mod, self.branch, run=True)
            self.assertFalse(result["passed"])
            summary = result["selectionComparison"]
            self.assertEqual((summary["actual"], summary["proposed"]), (24, 16))
            self.assertEqual([r["receipt"] for r in summary["failures"]], ["failure"])
            with wb.database(True) as con:
                saved, = wb.rows(con, "selection-comparison")
                self.assertEqual(saved["failures"], summary["failures"])
            write(self.feature, "scripts/unknown.ps1")
            commit(self.feature)
            self.assertFalse(changes.change(self.mod, self.branch)["selectionComparison"]["proposedExclusions"])

    def prose_flow(self):
        with patch.object(wb, "track"):
            return flow.start(self.mod, self.branch, "Full", "Docs", "Update guide", "author")["id"]

    def test_local_preview_retains_the_source_and_stops_at_new_attempts(self):
        import practice_plan as planner
        import workbench_practice as worlds
        self.start("hammer")
        target = planner.TARGET
        spec = changes.queue.build_spec("hammer", "main", "Full", True)
        old = dict(id="source", mod="hammer", kind="parity", spec=spec,
                   artifacts={target: dict(sha512="abc")}, state="PASS")
        data = dict(queue=[old], jobs=[dict(spec, id="receipt", queueId="source", local=False,
                                          outcome="PASS", stamp="1", counts={t: 1 for t in spec["targets"]})])
        self.enterContext(patch.object(wb, "parity_data", return_value=data))
        self.enterContext(patch.object(wb, "queue_rows", side_effect=lambda con: iter(data["queue"])))
        with wb.database():
            pass
        write(self.main, "README.md", "guide")
        middle = commit(self.main)
        write(self.main, ".github/workflows/build.yml", "name: Build")
        head = commit(self.main)
        git(self.main, "update-ref", "refs/remotes/origin/main", head)
        self.assertEqual(planner.main_source(data, self.mod, head), self.before)
        self.assertEqual(worlds.checked(old)["spec"]["revision"], self.before)
        for outcome in ("OPEN", "FAIL"):
            data["jobs"].insert(0, dict(spec, id="later", stamp="2", local=False, outcome=outcome))
            with self.assertRaises(worlds.pt.Refused):
                worlds.checked(old)
            self.assertEqual(planner.main_attempt(data, self.mod, head)["id"], "later")
            data["jobs"].pop(0)
        for state in ("RUNNING", "FAIL", "PASS"):
            data["queue"].insert(0, dict(old, id="new", state=state, spec=dict(spec, revision=middle)))
            self.assertEqual(planner.main_source(data, self.mod, head), middle)
            with self.assertRaises(worlds.pt.Refused):
                worlds.checked(old)
            data["queue"].pop(0)
        write(self.main, "docs/testing.md")
        different = commit(self.main)
        self.assertEqual(planner.main_source(data, self.mod, different), different)
        git(self.main, "update-ref", "refs/remotes/origin/main", different)
        with self.assertRaises(worlds.pt.Refused):
            worlds.checked(old)

    def test_prose_dispatch_and_verified_merge(self):
        import workbench_pilot as pilot
        self.start("hammer")
        write(self.feature, "README.md")
        head = commit(self.feature)
        key = self.prose_flow()  # Start after the edit. The comparison must still include it.
        with patch.object(flow.analysis, "regress", side_effect=AssertionError), \
                patch.object(changes.queue, "insert", side_effect=AssertionError), \
                patch.object(pilot, "graph", side_effect=AssertionError):
            sub = flow.submit(key)
            self.assertEqual(sub["plan"]["prose"]["base"], self.before)
            self.assertIsNone(sub["queueId"])
            self.assertIsNone(sub["parityId"])
            self.assertEqual(pilot.execute(sub["id"])["build"], "SKIPPED")
            self.assertEqual(flow.show(key)["status"], "HANDOFF")
            self.addCleanup(os.chdir, Path.cwd())
            os.chdir(self.main)
            self.assertTrue(bump_patch.merge_local(self.projects["hammer"]["repository"], self.branch, True))
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), head)
        self.assertEqual(flow.show(key)["build"], "SKIPPED")
        flow.close(key, "Verified docs")

    @unittest.skipUnless(shutil.which("pwsh"), "Requires PowerShell 7")
    def test_prose_merge_stops_before_packaging(self):
        self.start("hammer")
        write(self.feature, "README.md")
        head = commit(self.feature)
        for source in [*ROOT.glob("tools/workbench*.py"), ROOT / "tools/ecosystem.py",
                       ROOT / "tools/versioning/bump_patch.py", ROOT / "Build-PlaytestMod.ps1",
                       ROOT / "tools/playtest/riverside_delivery.py", ROOT / "tools/playtest/sync_jar.py",
                       ROOT / "worlds/field-day.json"]:
            dest = wb.HOME / source.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
        command = ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(wb.HOME / "Build-PlaytestMod.ps1"),
                   "hammer", "-MergeFrom", self.branch]
        merged = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(merged.returncode, 0, merged.stderr)
        self.assertIn("Merged prose only", merged.stdout)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), head)

    def test_prose_requires_current_inputs_and_respects_blocks(self):
        import workbench_pilot as pilot
        self.start("hammer")
        write(self.feature, "README.md")
        commit(self.feature)
        key = self.prose_flow()
        sub = flow.submit(key)
        flow.report(key, sub["id"], "review", "blocked", "reviewer", "Broken link")
        self.assertFalse(pilot.execute(sub["id"])["passed"])
        flow.report(key, sub["id"], "review", "pass", "reviewer", "Link verified")
        write(self.main, "other")
        commit(self.main)
        self.assertEqual(flow.show(key)["status"], "STALE")
        self.assertFalse(pilot.execute(sub["id"])["passed"])

    def test_brine_prose_and_explicit_build_take_separate_paths(self):
        import brine_release
        self.start("brine")
        write(self.feature, "README.md")
        head = commit(self.feature)
        repo = self.projects["brine"]["repository"]
        spec = dict(mod="brine", revision=head, branch=self.branch, dirty=None)
        result = dict(branch=self.branch, status="HANDOFF", revision=head, scope="Full",
                      submission="retry", history=[dict(id="retry", queueId="fresh")])
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.main)
        self.enterContext(patch.object(changes.queue, "build_spec", return_value=spec))
        self.enterContext(patch.object(changes.queue, "assert_pinned"))
        self.enterContext(patch.object(flow, "workflows", return_value=[result]))
        with wb.database():
            pass
        full = self.enterContext(patch.object(brine_release, "full", return_value=dict(id="fresh")))
        with patch.object(flow, "capture_handoffs", return_value=[dict(evidence=None)]):
            with changes.verified_merge(repo, self.branch, self.before, head):
                pass
            full.assert_called_once_with(spec)
            full.reset_mock()
        ready = [dict(evidence=dict(shipped=False, cases=[]))]
        with patch.object(flow, "capture_handoffs", return_value=ready), \
                patch.object(flow, "record_landing") as landing:
            with changes.verified_merge(repo, self.branch, self.before, head):
                pass
            full.assert_not_called()
            landing.assert_called_once_with(ready, head)

    def test_project_prose_and_force(self):
        import workbench_pilot as pilot
        self.mod = "minecraft-toolkit"
        self.main = self.root / self.projects[self.mod]["checkout"]
        self.main.mkdir(parents=True)
        git(self.main, "init", "-qb", "main")
        write(self.main, "README.md", "original")
        commit(self.main)
        git(self.main, "worktree", "add", "-qb", self.branch, str(self.feature))
        write(self.feature, "README.md", "changed")
        write(self.feature, "INTEGRATIONS.md", "companion")
        commit(self.feature)
        key = self.prose_flow()
        self.assertIn("prose", flow.submit(key)["plan"])
        with patch.object(pilot, "graph", side_effect=RuntimeError("normal build")):
            with self.assertRaisesRegex(RuntimeError, "normal build"):
                flow.submit(key, fresh=True)
            write(self.feature, "docs/testing.md")
            commit(self.feature)
            with self.assertRaisesRegex(RuntimeError, "normal build"):
                flow.submit(key)

    def test_hosted_push_pr_and_non_prose(self):
        import workbench_prose as prose
        self.start("hammer")
        write(self.feature, "README.md")
        head = commit(self.feature)
        event = dict(before=self.before, after=head)
        ref = "refs/heads/main"
        self.assertTrue(prose.hosted(self.main, "push", event, ref, head))
        for ev, payload, branch in [("workflow_dispatch", event, ref), ("push", event, "refs/tags/v1"),
                                    ("push", dict(event, forced=True), ref),
                                    ("push", dict(event, before="0"*40), ref),
                                    ("push", dict(event, after=self.before), ref)]:
            self.assertIsNone(prose.hosted(self.main, ev, payload, branch, head))
        git(self.main, "merge", "--no-ff", "-qm", "test", head)
        merge = git(self.main, "rev-parse", "HEAD")
        pr = dict(pull_request=dict(base=dict(sha=self.before), head=dict(sha=head)))
        self.assertTrue(prose.hosted(self.main, "pull_request", pr, "refs/pull/1/merge", merge))
        self.assertFalse(prose.hosted(self.main, "pull_request", pr, "refs/pull/1/merge", head))
        for path in ("README.md", "AGENTS.md", "docs/testing.md", "docs/riverside-agent.md", "docs/optional-integrations.md",
                     "riverside/README.md", "src/main/resources/guide.md", "docs/input.json",
                     ".github/workflows/test.yml", "src/main/java/Test.java"):
            before = git(self.feature, "rev-parse", "HEAD")
            write(self.feature, path, "a\0b" if path == "README.md" else "test")
            after = commit(self.feature)
            self.assertIsNone(prose.classify(self.feature, before, after), path)
        write(self.feature, "README.md", "final")
        end = commit(self.feature)
        self.assertFalse(prose.classify(self.feature, self.before, end))
        self.assertFalse(prose.classify(self.feature, end, self.before))
        (self.feature / "README.md").unlink()
        self.assertFalse(prose.classify(self.feature, end, commit(self.feature)))

    def test_docs_version_and_unrelated_unit_tests_are_noops(self):
        self.start("hammer")
        write(self.feature, "README.md")
        write(self.feature, "src/test/java/UnitTest.java")
        write(self.feature, "gradle.properties", "mod_id=hammer\nmod_version=0.0.2\n")
        commit(self.feature)
        with patch.object(checks, "execute") as launch:
            result = changes.change("hammer", self.branch, run=True)
            self.assertTrue(result["passed"])
            self.assertEqual(result["items"], [])
            launch.assert_not_called()

    def test_commit_after_planning_preserves_original_sha_and_blocks_merge(self):
        self.start("hammer")
        write(self.feature, "README.md")
        original = commit(self.feature)
        def new_tip(*args):
            write(self.feature, "src/main/java/Tool.java")
            commit(self.feature)
            return "plan"
        with patch.object(changes, "describe_launch", side_effect=new_tip):
            result = changes.change(self.mod, self.branch, run=True)
        self.assertFalse(result["passed"])
        self.assertEqual(result["revision"], original)
        self.assertEqual(result["superseded"], ["hammer"])
        self.assertEqual(result["items"], [])

    def test_launch_list_only_includes_checks_that_can_start(self):
        rows = [dict(status=state, suite="mining-light", target=state.lower())
                for state in ("UNAVAILABLE", "PASS", "BLOCKED", "INTERRUPTED", "PENDING", "SUPERSEDED")]
        self.assertEqual(changes.describe_launch("frenchies", "f"*40, rows),
                         "Workbench plan for frenchies ffffffffffff: mining-light (3): interrupted, pending, superseded")

    @unittest.skipUnless(shutil.which("pwsh"), "Requires PowerShell 7")
    def test_powershell_preflight_passes_docs_but_stops_on_missing_companions(self):
        self.start("hammer")
        for source in [*ROOT.glob("tools/workbench*.py"), ROOT / "tools/ecosystem.py",
                       ROOT / "tools/playtest/riverside_delivery.py", ROOT / "tools/playtest/sync_jar.py",
                       ROOT / "worlds/field-day.json", ROOT / "Invoke-SharedWheels.ps1", ROOT / "Invoke-WorkbenchIntegrations.ps1"]:
            dest = wb.HOME / source.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
        command = ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(wb.HOME / "Invoke-WorkbenchIntegrations.ps1"),
                   "-Mod", self.mod, "-Branch", self.branch]
        write(self.feature, "docs/testing.md")
        commit(self.feature)
        passed = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertIn("no new launches", passed.stdout)
        write(self.feature, "src/main/java/HammerKey.java")
        commit(self.feature)
        blocked = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("blocked the merge", blocked.stderr)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), self.before)

    def test_pin_only_sodium_one_loader_and_waystones_both(self):
        self.start("frenchies")
        pins = dict(schemaVersion=1, aliases={}, providers={"sodium":{"clientOnly":True}, "waystones":{}},
                    versions={game:{} for game in ecosystem.supported_games()})
        pins["versions"]["26.3"] = dict(sodium={"fabric":["maven.modrinth:AANobbMI:id"]})
        pins["versions"]["26.1.2"] = dict(waystones={"both":["maven.modrinth:LOpKHB2A:id"]})
        write(self.feature, "gradle/providers.json", json.dumps(pins))
        self.before = commit(self.feature)
        pins["versions"]["26.3"]["sodium"]["fabric"][0] += "2"
        write(self.feature, "gradle/providers.json", json.dumps(pins))
        self.assertEqual(self.select(), {("mining-light-sodium","26.3-fabric")})
        pins["versions"]["26.1.2"]["waystones"]["both"][0] += "2"
        write(self.feature, "gradle/providers.json", json.dumps(pins))
        self.assertEqual(self.select(), {("mining-light-sodium","26.3-fabric"),
                                        ("frenchies-providers","26.1.2-fabric"),
                                        ("frenchies-providers","26.1.2-neoforge")})
        pins["versions"]["26.3"]["sodium"]["fabric"] = ["maven.modrinth:unofficial:id"]
        write(self.feature, "gradle/providers.json", json.dumps(pins))
        with self.assertRaisesRegex(ValueError, "Unrecognized distribution"):
            self.select()

    def test_providers_follow_shared_boundary_and_sensitive_edits(self):
        self.start("frenchies")
        write(self.feature, "src/main/java/Animation.java", "pose();")
        self.assertEqual(self.select(), set())
        write(self.feature, "src/main/java/Animation.java", "DogBackpack.visible();")
        self.assertEqual(self.select(), {("frenchies-providers", "1.21.1-" + loader)
                                         for loader in ("fabric", "neoforge")})
        write(self.feature, "src/main/java/Animation.java", "stack.shrink(1);")
        self.assertEqual(len(self.select()), 3 * len(self.targets))

    def test_provider_inside_unchanged_version_guard_runs_on_affected_versions(self):
        self.start("frenchies")
        path = "src/main/java/Animation.java"
        write(self.feature, path, "//? if >=26.3 {\npose();\n//?}")
        self.before = commit(self.feature)
        write(self.feature, path, "//? if >=26.3 {\nDogBackpack.visible();\n//?}")
        selected = self.select()
        for target in self.targets:
            if target.startswith(("26.3-", "26.4.")):
                self.assertIn(("frenchies-providers", target), selected)

    def test_loader_and_shared_adapters(self):
        self.start("hammer")
        write(self.feature, "versions/26.4.1-neoforge/gradle.properties",
              "minecraft_version=26.4.1\nshared_target_version=26.3")
        self.before = commit(self.feature)
        write(self.feature, "versions/26.3-neoforge/target/main/java/X.java")
        self.assertEqual(self.select(), set())
        write(self.feature, "versions/26.3-neoforge/target/main/java/HammerKey.java")
        self.assertEqual(self.select(), {("companions", "26.3-neoforge")})
        write(self.feature, "src/fabric/java/WheelContent.java")
        self.assertEqual(self.select(), {("companions", "1.21.1-fabric"), ("companions", "26.3-neoforge")})
        write(self.feature, "src/main/java/Tool.java")
        self.assertEqual(len(self.select()), 2)

    def test_wheel_needs_only_its_two_participants_and_cannot_satisfy_a_release(self):
        self.start("hammer")
        self.repo("builders-workshop")
        write(self.feature, "src/main/java/HammerKey.java")
        write(self.feature, "src/fabricPlaytest/resources/fabric.mod.json")
        commit(self.feature)
        _, specs, _, rows = changes.plan(self.mod, self.branch)
        self.assertEqual(set(specs), {"hammer", "builders-workshop"})
        self.assertEqual([(r["target"], r["required"]) for r in rows],
                         [("1.21.1-neoforge", ["shared-wheels"])])
        self.assertEqual(set(rows[0]["loaded"]), {"hammer", "block_and_brush"})
        command = checks.command(rows[0], {m:Path(s["checkout"]) for m,s in specs.items()},
                                 self.root / "result.json", False)
        self.assertTrue(any(str(v).endswith("Invoke-SharedWheels.ps1") for v in command))
        self.assertNotIn("-FrenchiesDir", command)
        for other in ("frenchies", "florafauna"):
            self.repo(other)
        write(self.feature, "src/main/java/MiningModeData.java")
        commit(self.feature)
        both = changes.plan(self.mod, self.branch)[3][0]
        self.assertEqual(set(both["required"]), {"companions", "shared-wheels"})
        self.assertNotEqual(rows[0]["key"], both["key"])

    def test_concurrent_wheels_have_distinct_outputs_and_archive_logs_before_cleanup(self):
        self.start("hammer")
        self.repo("builders-workshop")
        for loader in ("fabric", "neoforge"):
            write(self.feature, "src/" + loader + "/java/HammerKey.java")
        commit(self.feature)
        barrier = Barrier(2)
        roots = []
        def command(row, paths, evidence, offline):
            roots.extend(paths.values())
            phase = paths["hammer"] / "probe.log"
            phase.write_text(row["target"])
            barrier.wait(timeout=25)
            self.assertEqual(phase.read_text(), row["target"])
            for mod, path in paths.items():
                self.assertEqual(git(path, "rev-parse", "HEAD"), row["revisions"][mod])
            game, loader = row["target"].split("-")
            payload = dict(status="passed", minecraft=game, loader=loader, scenarios={
                "shared-wheels":dict(status="passed", logs=[str(phase)], providers={k:"1" for k in row["loaded"]})})
            return [sys.executable, "-c", "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2])",
                    str(evidence), json.dumps(payload)]
        write(self.feature, ".gitignore", "*.log\n")
        commit(self.feature)
        with patch.object(checks, "command", side_effect=command), \
                patch.object(checks, "java_environment", return_value=os.environ.copy()):
            result = changes.change(self.mod, self.branch, run=True)
        self.assertTrue(result["passed"], result["items"])
        self.assertEqual(len(set(roots)), 4)
        self.assertFalse(any(p.exists() for p in roots))
        for row in result["items"]:
            checks.verify_evidence(row)

    def test_private_checkout_removes_long_loom_cache_paths(self):
        self.start("hammer")
        write(self.feature, ".gitignore", ".gradle/\n")
        tip = commit(self.feature)
        with checks.private_checkouts({"hammer": self.feature}, {"hammer": tip}, "123456abcdef7890") as roots:
            checkout = roots["hammer"]
            file = checkout / ".gradle" / "loom-cache" / ("a" * 110) / ("b" * 105) / "minecraft.jar"
            self.assertGreater(len(str(file)), 260)
            if os.name == "nt":
                file = Path("\\\\?\\" + str(file))
            file.parent.mkdir(parents=True)
            file.write_bytes(b"generated")
        self.assertFalse(checkout.exists())
        self.assertNotIn(checkout.name, git(self.main, "worktree", "list", "--porcelain"))

    def test_private_failure_preserves_phase_and_only_retires_its_own_checkout(self):
        self.start("hammer")
        write(self.feature, ".gitignore", ".tmp/\n")
        tip = commit(self.feature)
        attempt = "abcdef1234560123"
        with self.assertRaisesRegex(ValueError, "test failure"):
            with checks.private_checkouts({"hammer": self.feature}, {"hammer": tip}, attempt) as roots:
                scratch = roots["hammer"]
                phase = ".tmp/world-playtests/private/hammer/phase-1.log"
                write(scratch, phase, "guarded failure")
                raise ValueError("test failure")
        self.assertFalse(scratch.exists())
        self.assertTrue(self.feature.is_dir())
        self.assertEqual((wb.DATA / "integrations" / attempt / "failure/hammer" / phase).read_text(), "guarded failure")

    def test_namespace_transition_only_builds_registered_id(self):
        self.start("builders-workshop")
        write(self.main, "gradle.properties", "mod_id=previous_id\nmod_version=0.0.1\n")
        previous = commit(self.main)
        git(self.feature, "merge", "--ff-only", previous)
        write(self.feature, "gradle.properties", "mod_id=block_and_brush\nmod_version=0.0.1\n")
        commit(self.feature)
        for name in ("hammer", "florafauna", "frenchies"):
            self.repo(name)
        base, specs, _, _ = changes.plan(self.mod, self.branch)
        self.assertEqual(base["revision"], previous)
        self.assertEqual(specs[self.mod]["modId"], "block_and_brush")
        with self.assertRaisesRegex(ValueError, "wrong mod ID"):
            changes.queue.build_spec(self.mod, "main", "Full", False)

    def test_explicit_paired_feature_pins_clean_companion_tip(self):
        self.start("hammer")
        write(self.feature, "src/playtest/java/Test.java")
        commit(self.feature)
        for name in ("florafauna", "builders-workshop", "frenchies"):
            self.repo(name)
        companion = self.root / "florafauna/main"
        paired = self.root / "paired"
        git(companion, "worktree", "add", "-qb", self.branch, str(paired))
        write(paired, "scripts/test_integrations.ps1")
        revision = commit(paired)
        with patch.dict(os.environ, MINECRAFT_PAIRED_FEATURES="florafauna"):
            result = changes.change(self.mod, self.branch)
            self.assertEqual(len(result["items"]), 1)
            for row in result["items"]:
                self.assertEqual(row["revisions"]["florafauna"], revision)
            write(paired, "dirty")
            with self.assertRaisesRegex(ValueError, "Dirty integration companion"):
                changes.plan(self.mod, self.branch)
            write(companion, "other")
            commit(companion)
            with self.assertRaisesRegex(ValueError, "latest companion main"):
                changes.plan(self.mod, self.branch)

    def record_full(self, queued=None):
        spec = changes.queue.build_spec(self.mod, self.branch, "Full", False)
        mod_id = spec["modId"]
        for target in spec["targets"]:
            jar = ecosystem.package_path(self.feature, target, f"{mod_id}-{target}-0.0.1.jar")
            jar.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(jar, "w") as z:
                z.writestr("target", target)
                if target.endswith("-fabric"):
                    z.writestr("fabric.mod.json", json.dumps(dict(id=mod_id, version="0.0.1")))
                else:
                    z.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="{mod_id}"\nversion="0.0.1"\n')
        run = wb.begin(self.feature, "Full", spec["targets"], queued)
        if queued:
            jars = changes.queue.store_artifacts(spec)
            with wb.database() as con:
                changes.queue.save(con, changes.queue.lookup(con, queued), "PASS", artifacts=jars)
        else:
            gate.seal(run)
        wb.finish(run, "PASS", dict.fromkeys(spec["targets"], 1))
        return run

    def test_direct_full_is_a_verified_maintenance_and_release_source(self):
        import workbench_release as release
        import workbench_maintenance as maintenance
        self.start("hammer")
        write(self.feature, ".gitignore", "build/\n")
        revision = commit(self.feature)
        run = self.record_full()
        git(self.main, "merge", "--ff-only", self.branch)
        spec = changes.queue.build_spec(self.mod, "main", "Full", False)
        def check():
            with wb.database(True) as con:
                return release.artifacts(wb.parity_data(con), spec, self.mod, revision, "0.0.1")
        self.assertEqual(check()["source"], run)
        with wb.database(True) as con:
            data = wb.parity_data(con)
            job = changes.queue.build_source(con, run)
            self.assertEqual(job["spec"], spec)
            self.assertEqual(job["artifacts"], check()["jars"])
        data.update(coverage=[dict(mod=self.mod, revision=revision, targets=self.targets,
                                   builds=dict.fromkeys(self.targets, "PASS"), twoPlayerGameTest="PASS")],
                    restarts=[], explorations=[], benchmarks=[], regressions=[], baselines=[])
        self.assertTrue(any(run in (r["command"] or "") for r in maintenance.rank(data)))
        archive = changes.queue.artifact_path(job["artifacts"][self.targets[0]]["sha512"])
        raw = archive.read_bytes()
        archive.write_bytes(b"damaged")
        self.assertEqual(check()["status"], "BLOCKED")
        archive.write_bytes(raw)
        with wb.database() as con:
            key = changes.queue.insert(con, spec)
        self.assertEqual(check()["status"], "BLOCKED")
        with wb.database() as con:
            changes.queue.complete(con, changes.queue.lookup(con, key), "CANCELLED")
        self.assertEqual(check()["status"], "PASS")
        later = wb.begin(self.main, "Full", self.targets)
        self.assertEqual(check()["status"], "BLOCKED")
        wb.finish(later, "FAIL", {})
        self.assertEqual(check()["status"], "BLOCKED")
        with wb.database(True) as con, self.assertRaises(ValueError):
            changes.queue.build_source(con, run)

    def record_case(self, target, scenario="cut"):
        event = gate.begin(self.mod, self.branch, target, scenario, "tester")
        log = self.root / "observed.log"
        log.write_text("PASS exact perimeter")
        gate.finish(event["id"], "pass", log, "PASS exact perimeter")
        return event["id"]

    def test_version_fix_survives_followup_and_adds_only_declared_loader(self):
        self.start("hammer")
        write(self.feature, "src/main/java/Tool.java", "model(-1.21F);")
        git(self.feature, "add", ".")
        git(self.feature, "commit", "-qm", "Fix settings on 26.1.2\n\nMinecraft-Targets: 26.4.1-neoforge")
        write(self.feature, "README.md", "Follow-up")
        commit(self.feature)
        plan = gate.preview(self.mod, self.branch)
        self.assertEqual(plan["versionTargets"], ["26.1.2-fabric", "26.1.2-neoforge", "26.4.1-neoforge"])
        self.assertEqual(len(plan["gameplayTargets"]), 4)
        git(self.feature, "commit", "--allow-empty", "-qm", "Typo\n\nMinecraft-Targets: 1.21.1-forge")
        with self.assertRaisesRegex(ValueError, "Invalid Minecraft-Targets"):
            gate.preview(self.mod, self.branch)

    def test_unchanged_conditional_and_removed_item_operation(self):
        self.start("hammer")
        path = "src/main/java/Tool.java"
        source = "//? if >=26.1 {\nmodern();\n//?} else {\nlegacy();\n//?}\n"
        write(self.feature, path, source)
        base = commit(self.feature)
        write(self.feature, path, source.replace("legacy()", "refundDisplacedItems(stack)"))
        head = commit(self.feature)
        def compare(before, after):
            return policy.policy(dict(checkout=self.feature, mod=self.mod, revision=after,
                                      targets=self.targets), before)
        for before, after in [(base, head), (head, base)]:
            plan = compare(before, after)
            self.assertTrue(plan["review"])
            self.assertEqual(plan["versionTargets"], ["1.21.1-fabric", "1.21.1-neoforge"])
            self.assertEqual(set(plan["gameplayTargets"]), set(self.targets))

    def test_loader_guard_does_not_request_other_loader(self):
        self.start("builders-workshop")
        source = "//? if >=26.1 {\nuseNewAPI();\n//?}\n"
        write(self.feature, "src/neoforge/java/Widget.java", source)
        commit(self.feature)
        plan = gate.preview(self.mod, self.branch)
        self.assertEqual(set(plan["gameplayTargets"]), {t for t in self.targets if t.endswith("-neoforge")})
        self.assertEqual(plan["versionTargets"], [])

    def test_named_gametest_needs_exact_completion(self):
        name = "florafauna:dash_safe_landing"
        def verify(text):
            gate.verify_outcome("florafauna", "dash-safe-landing", text.encode(), name)
        success = "\nAll 1 required tests passed :)"
        for selector in (f"Will run tests matching {name} (1 tests)",
                         f"Each test that matches {name} will be run 1 times (total: 1)",
                         f"Running test batch '{name}:0' (1 tests)..."):
            verify(selector + success)
            for bad in (selector, success + selector, selector + "\n1 required tests failed",
                        selector + success + "\n1 required tests failed",
                        selector + success + "\nBUILD FAILED", selector + success + success,
                        selector + success.replace("1", "2"), name + selector.replace(name, "other:id") + success):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    verify(bad)
        batch = "Running test batch 'example:motion:0' (1 tests)"
        with self.assertRaises(ValueError):
            gate.verify_outcome("hammer", "new-case", batch.encode(), "example:motion")
        gate.verify_outcome("hammer", "new-case", (batch + success).encode(), "example:motion")
        case = f'<testcase name="{name}"/>'
        verify("<testsuite>" + case + "</testsuite>")
        for bad in (case + case, case + "<failure/>", case + "<error/>", case + "<skipped/>",
                    case.replace("/>", ' status="notrun"/>'), case[:-1], case.replace(name, name + "2")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify("<testsuite>" + bad + "</testsuite>")
        with self.assertRaises(ValueError):
            verify('<testsuite failures="1">' + case + "</testsuite>")

    def test_archived_selector_alone_is_invalid_even_with_matching_hash(self):
        import hashlib
        with wb.database() as con:
            raw = b"Will run tests matching florafauna:dash_safe_landing (1 tests)"
            digest = hashlib.sha256(raw).hexdigest()
            write(wb.DATA, "gameplay/" + digest, raw.decode())
            spec = dict(mod="florafauna", branch=self.branch, targets=self.targets)
            row = dict(spec, target=self.targets[0], scenario="dash-safe-landing", revision="a"*40)
            wb.append(con, "gameplay-start", wb.now(), row, "old")
            wb.append(con, "gameplay-result", wb.now(), dict(row, sha256=digest, marker=raw.decode(),
                      case="old", result="pass"), "result-old")
            with self.assertRaisesRegex(ValueError, "gameplay receipt"):
                gate.gameplay(con, spec, [self.targets[0]], lambda rev: True)

    def test_mailbox_and_pinned_circle_evidence(self):
        for mod, path, scenario in (("frenchies", "MailboxBlock.java", "mail-power"),
                                    ("builders-workshop", "BrushPackets.java", "air-placement")):
            _, cases = regressions.requirements(mod, [path], self.targets, self.targets)
            self.assertEqual(cases, {t:[scenario] for t in self.targets})
        with self.assertRaises(ValueError):
            gate.verify_outcome("frenchies", "mail-power",
                                b'<testsuite><testcase name="other"/></testsuite>', "other")
        scroll = "Brush Studio OK: scroll once at the pinned Circle to increase its radius"
        complete, end = "Brush Studio OK: Air placement complete", "Brush Studio: PASS"
        gate.verify_outcome("builders-workshop", "air-placement", (scroll+complete+end).encode(), end)
        for bad in [end, end+scroll+complete, complete+scroll+end, scroll+complete+end+"BUILD FAILED"]:
            with self.assertRaises(ValueError):
                gate.verify_outcome("builders-workshop", "air-placement", bad.encode(), end)

    def test_unchanged_gradle_adapter_and_removed_call_add_runtime_both_loaders(self):
        self.start("hammer")
        script = "gradle/version-compat.gradle"
        source = "src/main/java/Move.java"
        write(self.feature, script, "direction = stonecutter.eval(current.version, '>=26.4')\n"
              "replace('player.doCheckFallDamage(', 'player.fall(')\n")
        write(self.feature, source, "player.doCheckFallDamage(0);\nother();")
        before = commit(self.feature)
        for code, expected in [("player.doCheckFallDamage(0);\nextra();", True), ("other();", True),
                               ("unrelated();", False)]:
            write(self.feature, source, code)
            after = commit(self.feature)
            plan = policy.policy(dict(checkout=self.feature, mod=self.mod, revision=after,
                                      targets=self.targets), before)
            self.assertEqual(plan["versionTargets"], [t for t in self.targets if t.startswith("26.4")] if expected else [])
            before = after

    def test_dash_requires_original_and_new_callback_without_adapter_in_diff(self):
        self.start("florafauna")
        write(self.feature, "src/main/java/DashPayload.java", "aim();")
        plan = policy.policy(dict(checkout=self.feature, mod=self.mod, revision=commit(self.feature),
                                  targets=self.targets), self.before)
        self.assertEqual(plan["gameplayCases"], {t:["dash-safe-landing"] for t in self.targets
                                                 if t.startswith(("1.21.1-", "26.3-", "26.4."))})

    def test_hosted_failure_only_blocks_matching_release_and_newer_observation_wins(self):
        import workbench_network as network
        import workbench_release as release
        project, rev = self.projects["hammer"], "a"*40
        run = dict(headSha=rev, databaseId=123, status="completed", conclusion="failure")
        with patch.object(network.subprocess, "check_output", return_value=json.dumps([run])) as gh:
            network.observe_ci("hammer", rev)
            self.assertIn("--commit", gh.call_args.args[0])
            self.assertNotEqual(gh.call_args.kwargs["timeout"], None)
        self.assertIsNone(release.hosted_failure(project, "b"*40))
        failure = release.hosted_failure(project, rev)
        self.assertEqual(failure["status"], "BLOCKED")
        self.assertEqual(failure["runs"], ["https://github.com/jeremyepling/hammer/actions/runs/123"])
        with patch.object(network.subprocess, "check_output", side_effect=OSError):
            with self.assertRaises(ValueError):
                network.observe_ci("hammer", rev)
        self.assertEqual(release.hosted_failure(project, rev), failure)
        old = wb.HOME / "evidence/workbench/zzz" / f"ci-hammer-{rev}.json"
        write(old.parent, old.name, json.dumps([run]))
        os.utime(old, (1,1))
        for status, conclusion in [("in_progress", ""), ("completed", "success")]:
            update = dict(run, status=status, conclusion=conclusion)
            with patch.object(network.subprocess, "check_output", return_value=json.dumps([update])):
                network.observe_ci("hammer", rev)
            self.assertIsNone(release.hosted_failure(project, rev))

    def test_nested_guard_handles_else_if_and_unknown_provider(self):
        changeset = [" //? if has_provider {", " //? if >=26.4 {", " other();",
                     " //?} else if >=26.1 && <26.3 {", "+patched();", " //?}", " //?}"]
        self.assertEqual(policy.guarded_targets(changeset, self.targets),
                         {"26.1.2-fabric", "26.1.2-neoforge"})

    def test_known_delivery_failure_needs_named_case_on_both_legacy_loaders(self):
        self.start("frenchies")
        write(self.feature, ".gitignore", "build/\n")
        write(self.feature, "src/main/java/delivery/DeliveryScreen.java")
        commit(self.feature)
        # Isolate the client receipt check from Frenchies package/provider validation.
        self.enterContext(patch.object(gate, "parity", return_value="full"))
        with wb.database():
            pass
        preview = lambda: gate.preview(self.mod, self.branch)
        plan = preview()
        self.assertEqual(plan["gameplayCases"], {"1.21.1-fabric":["delivery"], "1.21.1-neoforge":["delivery"]})
        for target in plan["gameplayTargets"]:
            self.record_case(target)
        self.record_case("1.21.1-fabric", "delivery")
        self.assertIn("1.21.1-neoforge / delivery", preview()["gap"])
        self.record_case("1.21.1-neoforge", "delivery")
        self.assertIn("evidence", preview())
        retry = gate.begin(self.mod, self.branch, "1.21.1-fabric", "delivery", "tester")
        gate.finish(retry["id"], "fail", note="crash")
        self.assertIn("1.21.1-fabric / delivery", preview()["gap"])

    def test_known_paint_regression_needs_the_exact_passing_method_everywhere(self):
        self.start("builders-workshop")
        write(self.feature, ".gitignore", "build/\n")
        write(self.feature, "src/main/java/brush/PaintIntentV1.java")
        commit(self.feature)
        preview = lambda: gate.preview(self.mod, self.branch)
        plan = preview()
        method = "occludedLipStillCastsShadowButCannotBePainted"
        owner = "net.j40climb.mallet.brush.PaintIntentV1Test"
        self.assertEqual(plan["unitTests"], [owner + "#" + method])
        def report(t, result):
            write(self.feature, f"versions/{t}/build/test-results/test/TEST-paint.xml",
                  f'<testsuite><testcase classname="{owner}" name="unrelated()"/>'
                  f'<testcase classname="{owner}" name="{method}()">{result}</testcase></testsuite>')
        for t in self.targets:
            report(t, "")
        report(self.targets[-1], "<skipped/>")
        self.record_full()
        self.assertIn(method, preview()["gap"])
        report(self.targets[-1], "")
        self.record_full()
        for target in plan["gameplayTargets"]:
            self.record_case(target)
        self.assertIn("evidence", preview())

    def test_historical_item_and_gameplay_triggers(self):
        for path, operation in [("Tool.kt", "migrateLegacyStack(stack)"), ("HammerItem.java", "HammerEnchantments.normalize(stack)"),
                                ("edit/MalletPlanner.java", "Cell before = displaced.get(p)"),
                                ("Handler.java", "rollbackFailedGrant()"), ("Items.kt", "recoverCargo()")]:
            with self.subTest(operation=operation):
                self.assertTrue(policy.review_reasons(None, None, None, ["src/main/java/"+path], [operation]))
        self.assertFalse(policy.review_reasons(None, None, None, ["src/test/java/RefundTest.java"], ["refund()"]))
        units, cases = regressions.requirements("hammer", ["HammerItem.java"], self.targets, self.targets)
        self.assertIn("progression-enchantments", cases["26.3-neoforge"])
        self.assertIn("adaptive-progress-and-saved-stack", cases["1.21.1-fabric"])
        units, cases = regressions.requirements("frenchies", ["SwimPose.java"], self.targets, self.targets)
        self.assertTrue(any("newlyTrackedDiver" in method for method in units))
        self.assertEqual(cases["26.3-fabric"], ["adventureswim"])
        for source in ("DashPayload", "ServerPlayerAdaptationMixin", "SymbioteAbilityEvents"):
            _, cases = regressions.requirements("florafauna", [source + ".java"], self.targets, ["26.3-fabric"])
            self.assertEqual(cases, {"26.3-fabric": ["dash-safe-landing"]})
        for path, method in [("PaintInsightsV1", "measuredProvider"), ("BrushRequests", "lateCloseReply"),
                             ("Plan", "occupiedDestinations"), ("Engine", "identicalReplacement")]:
            units, _ = regressions.requirements("builders-workshop", [path+".java"], self.targets, self.targets)
            self.assertTrue(any(method in case for case in units))

    def test_mallet_terrain_and_air_regressions(self):
        for name in ("ExtrudePlants", "SurfaceFinder"):
            _, cases = regressions.requirements("builders-workshop", [name + ".java"], self.targets, self.targets)
            self.assertEqual(cases, {t: ["survival_material_freedom"] for t in self.targets})
        units, _ = regressions.requirements("builders-workshop", ["BrushPackets.java"], self.targets, self.targets)
        self.assertIn("net.j40climb.mallet.BrushPacketsTest#airTargetsAcceptOnlyPinnedCircleAdjustments", units)

    def test_shared_gameplay_starts_fast_and_transfer_requires_every_target(self):
        self.start("hammer")
        write(self.feature, "src/main/java/Tool.java")
        commit(self.feature)
        plan = gate.preview("hammer", self.branch)
        self.assertEqual(plan["gameplayTargets"], ["1.21.1-neoforge"])
        self.assertEqual(plan["review"], [])
        write(self.feature, "src/main/java/Tool.java", "stack.shrink(1);")
        commit(self.feature)
        plan = gate.preview("hammer", self.branch)
        self.assertEqual(set(plan["gameplayTargets"]), set(self.targets))
        self.assertTrue(plan["review"])
        result = dict(mod="hammer", branch=self.branch)
        with wb.database():
            pass
        with self.assertRaisesRegex(ValueError, "Independent review"):
            flow.require_handoff(result, [], plan)
        with patch.object(changes, "affected", return_value=set()), patch.object(
                flow.analysis, "regress", return_value={}):
            key = flow.start(self.mod, self.branch, "Full", "Transfer", "Items conserved", "author")["id"]
            attempt = flow.submit(key, pilot=False)
            self.assertTrue(attempt["review"])
            self.assertEqual(attempt["plan"]["mergeRequirements"]["review"], plan["review"])
            with self.assertRaisesRegex(ValueError, "independent reviewer"):
                flow.report(key, attempt["id"], "review", "pass", "author", "Self review")
            flow.report(key, attempt["id"], "review", "pass", "reviewer", "Checked conservation")
            self.assertNotIn("minecraft_mod_reviewer", flow.show(key)["next"])

    def test_named_unit_coverage_instead_of_a_game_launch(self):
        self.start("hammer")
        write(self.feature, ".gitignore", "build/\n")
        write(self.feature, "src/main/java/net/j40climb/hammer/common/item/abilities/multiblock/MiningGeometry.java")
        commit(self.feature)
        self.record_full()
        row = gate.preview("hammer", self.branch)
        self.assertFalse(row["gameplayTargets"])
        self.assertIn("MiningGeometryTest", row["gap"])
        for t in self.targets:
            write(self.feature, f"versions/{t}/build/test-results/test/TEST-logic.xml",
                  '<testsuite><testcase classname="test.MiningGeometryTest" name="shape"/></testsuite>')
        run = self.record_full()
        self.assertEqual(gate.preview("hammer", self.branch)["evidence"]["parity"], run)

    def test_documentation_reuses_evidence_and_release_requires_archives(self):
        import workbench_release as release
        self.start("hammer")
        write(self.feature, ".gitignore", "build/\n")
        write(self.feature, "src/main/resources/assets/hammer/lang/en_us.json", "{}")
        head = commit(self.feature)
        run = self.record_full()
        spec = changes.queue.build_spec(self.mod, self.branch, "Full", False)
        with wb.database(True) as con:
            jar = gate.lookup(con, "direct-jars", "jars-" + run)["artifacts"][self.targets[0]]
        changes.queue.artifact_path(jar["sha512"]).unlink()
        self.assertEqual(gate.verify(spec, self.before)["parity"], run)
        with wb.database(True) as con:
            release_check = release.artifacts(wb.parity_data(con), spec, "hammer", head, "0.0.1")
        self.assertEqual(release_check["status"], "BLOCKED")
        write(self.feature, "docs/usage.md", "Documentation")
        commit(self.feature)
        self.assertEqual(gate.preview("hammer", self.branch)["evidence"]["parity"], run)
        write(self.feature, "src/main/resources/assets/hammer/lang/en_us.json", '{"name":"Tool"}')
        commit(self.feature)
        self.assertIn("Full parity", gate.preview("hammer", self.branch)["gap"])

    def test_clean_main_advance_integrates_before_planning_and_conflicts_leave_no_edits(self):
        self.start("hammer")
        write(self.feature, "README.md", "mine")
        commit(self.feature)
        write(self.main, "docs/base.md", "base")
        main = commit(self.main)
        changes.refresh_base("hammer", self.branch, False)
        self.assertEqual(git(self.feature, "rev-parse", "HEAD^2"), main)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), main)
        write(self.main, "README.md", "theirs")
        commit(self.main)
        before = git(self.feature, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "Cannot integrate"):
            changes.refresh_base("hammer", self.branch, False)
        self.assertEqual(git(self.feature, "rev-parse", "HEAD"), before)
        self.assertFalse(git(self.feature, "status", "--porcelain"))

    def test_clean_update_reruns_combined_checks_and_does_not_advance_main(self):
        self.start("hammer")
        write(self.feature, "src/main/java/Tool.java")
        commit(self.feature)
        write(self.main, "src/main/java/Second.java")
        base = commit(self.main)
        import workbench_pilot as pilot
        with patch.object(pilot, "pins", return_value={}), patch.object(
                changes.queue, "run", side_effect=lambda selected: {selected[0]: "FAIL"}) as run:
            with self.assertRaisesRegex(ValueError, "Combined feature Full parity failed"):
                changes.refresh_base("hammer", self.branch, False)
        job, = run.call_args.kwargs["selected"]
        with wb.database(True) as con:
            spec = changes.queue.lookup(con, job)["spec"]
        self.assertEqual(git(self.feature, "rev-parse", "HEAD"), spec["revision"])
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), base)
        self.assertEqual(spec["scope"], "Full")

    def test_empty_integrations_cannot_bypass_full_or_gameplay(self):
        self.start("hammer")
        write(self.feature, ".gitignore", "build/\n")
        write(self.feature, "src/fabric/java/Tool.java")
        head = commit(self.feature)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.main)
        repo = self.projects["hammer"]["repository"]
        self.enterContext(patch.object(changes, "affected", return_value=set()))
        def check():
            with changes.verified_merge(repo, self.branch, self.before, head):
                pass
        with self.assertRaisesRegex(ValueError, "Full parity"):
            check()
        run = self.record_full()
        with self.assertRaisesRegex(ValueError, "gameplay evidence"):
            check()
        targets = gate.preview("hammer", self.branch)["gameplayTargets"]
        self.assertEqual(set(targets), {t for t in self.targets if t.endswith("-fabric")})
        for target in targets:
            self.record_case(target)
        check()
        with wb.database(True) as con:
            jar = gate.lookup(con, "direct-jars", "jars-" + run)["artifacts"][targets[0]]
        archived = changes.queue.artifact_path(jar["sha512"])
        valid = archived.read_bytes()
        archived.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "damaged"):
            check()
        archived.write_bytes(valid)
        failed = gate.begin("hammer", self.branch, targets[0], "cut", "tester")
        with self.assertRaisesRegex(ValueError, "fresh"):
            gate.finish(failed["id"], "pass", self.main/"gradle.properties", "wrong")
        gate.finish(failed["id"], "fail")
        with self.assertRaisesRegex(ValueError, "gameplay receipt"):
            check()
        self.record_case(targets[0])
        check()
        later = wb.begin(self.feature, "Full", self.targets)
        wb.finish(later, "FAIL", {})
        with self.assertRaisesRegex(ValueError, "Full parity"):
            check()
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), self.before)

    def test_companions_use_main_and_merge_requires_current_evidence(self):
        self.start("hammer")
        for name in ("florafauna", "builders-workshop", "frenchies"):
            self.repo(name)
        write(self.feature, "versions/26.3-fabric/target/main/java/MiningModeData.java")
        write(self.feature, ".gitignore", "*.log\nbuild/\n")
        after = commit(self.feature)
        git(self.main, "update-ref", "refs/remotes/origin/" + self.branch, after)
        original = Path.cwd()
        self.addCleanup(os.chdir, original)
        os.chdir(self.main)
        def merge():
            bump_patch.merge_local(self.projects["hammer"]["repository"], self.branch)
        def run(fail):
            phase = self.feature / "phase-1.log"
            phase.write_bytes(b"verified phase\r\n")
            def command(row, paths, evidence, offline):
                for m, folder in paths.items():
                    self.assertNotIn(folder, (self.feature.resolve(), (self.root / m / "main").resolve()))
                    self.assertEqual(git(folder, "rev-parse", "HEAD"), row["revisions"][m])
                local_log = paths["hammer"] / phase.name
                local_log.write_bytes(phase.read_bytes())
                return [sys.executable, "-c", "raise SystemExit(1)" if fail else
                        "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2])",
                        str(evidence), json.dumps(dict(status="passed", minecraft="26.3", loader="fabric",
                        scenarios={s:dict(status="passed", logs=[str(local_log)], providers={k:"1" for k in row["loaded"]})
                                   for s in row["required"]}))]
            with patch.object(checks, "command", side_effect=command) as launch, \
                    patch.object(checks, "java_environment", return_value=os.environ.copy()):
                result = changes.change(self.mod, self.branch, run=True)
                phase.unlink()
                self.assertEqual(len(result["items"]), 1)
                launch.assert_called_once()
                return result
        with self.assertRaisesRegex(ValueError, "Affected integrations"):
            merge()
        self.assertFalse(run(True)["passed"])
        with self.assertRaisesRegex(ValueError, "Affected integrations"):
            merge()
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), self.before)
        passed = run(False)
        self.assertTrue(passed["passed"])
        with patch.object(checks, "execute") as launch:
            self.assertTrue(changes.change(self.mod, self.branch, run=True)["passed"])
            launch.assert_not_called()
        archived = json.loads(Path(passed["items"][0]["evidence"]).read_bytes())
        phase = Path(archived["scenarios"]["companions"]["logs"][0])
        phase.write_bytes(b"verified phase\n")
        with self.assertRaisesRegex(ValueError, "Affected integrations"):
            merge()
        phase.write_bytes(b"verified phase\r\n")
        Path(passed["items"][0]["evidence"]).write_text("changed")
        with self.assertRaisesRegex(ValueError, "Affected integrations"):
            merge()
        self.assertTrue(run(False)["passed"])
        companion = self.root / "frenchies/main"
        write(companion, "src/main/java/Companion.java")
        commit(companion)
        with self.assertRaisesRegex(ValueError, "Affected integrations"):
            merge()
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), self.before)
        current = run(False)
        self.assertTrue(current["passed"])
        with patch.object(flow.analysis, "regress", return_value={}):
            key = flow.start(self.mod, self.branch, "Full", "Tool", "Select tool", "owner")["id"]
            attempt = flow.submit(key, pilot=False)  # Legacy inline handoff without a queue graph.
        self.record_full(attempt["queueId"])
        self.record_case("26.3-fabric")
        handoff, = flow.capture_handoffs(changes.change(self.mod, self.branch))
        self.assertEqual(handoff["checks"], {"verify": "pass"})
        self.assertEqual(handoff["evidence"]["parity"], handoff["parityId"])
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            with changes.verified_merge(self.projects[self.mod]["repository"], self.branch, self.before, after):
                raise RuntimeError("interrupted")
        self.assertNotIn("landing", flow.show(key))
        merge()
        self.assertEqual(git(self.main, "rev-parse", "HEAD^"), after)
        with patch.object(changes, "change", side_effect=AssertionError("Replanned against moved main")):
            handoff = flow.show(key)
            self.assertEqual(handoff["status"], "HANDOFF")
            self.assertEqual(handoff["landing"]["base"], self.before)
            self.assertEqual(handoff["landing"]["parityId"], handoff["history"][0]["evidence"]["parity"])
            self.assertEqual(handoff["landing"]["localMain"], git(self.main, "rev-parse", "HEAD"))
            self.assertEqual(handoff["integrations"][0]["sha256"], current["items"][0]["sha256"])
            flow.close(key, "Delivered")
            self.assertEqual(flow.show(key)["status"], "CLOSED")

    def test_misleading_patch_marker_cannot_cover_other_changes(self):
        self.start("hammer")
        original = Path.cwd()
        self.addCleanup(os.chdir, original)
        os.chdir(self.main)
        self.assertEqual(bump_patch.verified_landing(self.before), self.before)
        write(self.main, "gradle.properties", "mod_id=hammer\nmod_version=0.0.2\nother=changed\n")
        git(self.main, "commit", "-qam", "Minecraft-Patch-For: " + self.before)
        with self.assertRaisesRegex(ValueError, "Unexpected local main"):
            bump_patch.verified_landing(self.before)

    def test_unavailable_slot_does_not_launch(self):
        self.start("builders-workshop")
        pins = dict(schemaVersion=1, aliases={}, providers={}, versions={g:{} for g in ecosystem.supported_games()})
        write(self.feature, "gradle/providers.json", json.dumps(pins))
        write(self.feature, "src/gametest/java/Fixture.java")
        commit(self.feature)
        with patch.object(checks, "execute") as launch:
            result = changes.change(self.mod, self.branch, run=True)
            self.assertFalse(result["passed"])
            self.assertEqual(sum(r["status"]=="UNAVAILABLE" for r in result["items"]), 2)
            self.assertEqual(sum(r["status"]=="BLOCKED" for r in result["items"]), 6)
            launch.assert_not_called()

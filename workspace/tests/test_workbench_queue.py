import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import workbench as wb
import workbench_queue as queue
import workbench_mcp as mcp
from playtest.sync_jar import digest

TARGET = "26.3-fabric"


class ProjectCommands(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows Gradle wrapper")
    def test_guarded_tasks_keep_single_build_intact_and_limit_wands_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            key = "a" * 32
            (home/".workbench"/"runs"/key).mkdir(parents=True)
            (home/"tools").mkdir()
            shutil.copyfile(WORKSPACE/"Invoke-WorkbenchJob.ps1", home/"Invoke-WorkbenchJob.ps1")
            (home/"Invoke-MinecraftCheck.ps1").write_text(
                "param($JobId,$Kind,$Checkout,$GradleTarget,$Run)\n"
                "if($Kind -ne 'Build' -or !$JobId) { throw 'Missing job guard' }\n"
                "$workbenchLockMilliseconds = 0\n& $Run\n")
            (home/"gradlew.bat").write_text("@echo %* > tasks.txt\n")
            (home/"tools/workbench_queue.py").write_text(
                "import json,os,sys\nif sys.argv[2]=='load': print(json.dumps(dict(kind='project',"
                "mod=os.environ['TEST_PROJECT'],checkout=os.getcwd(),targets=['1.21.1-neoforge','26.1.2-fabric','26.1.2-neoforge'])))\n")
            for mod, tasks in [("minecraft-toolkit", ["build"]),
                               ("wands", [":1.21.1-neoforge:build",":26.1.2-fabric:build",":26.1.2-neoforge:build","--configure-on-demand"])]:
                subprocess.run(["pwsh","-NoProfile","-File","Invoke-WorkbenchJob.ps1","-Id",key],cwd=home,
                               env=dict(os.environ,TEST_PROJECT=mod),check=True,timeout=30)
                self.assertEqual((home/"tasks.txt").read_text().split(),
                                 tasks+["--offline","--console=plain","-PskipPlaytestSync"])


class QueueTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "workspace"
        self.home.mkdir()
        for name in ["ecosystem.json", "worlds/field-day.json", "worlds/practice.json", "tools/practice_plan.py", "tools/playtest/practice.py", "tools/workbench_regressions.py", "tools/workbench.py", "tools/workbench_coordinator.py", "tools/workbench_integrations.py",
                     "tools/workbench_changes.py", "tools/workbench_storage.py", "tools/workbench_disk.py", "tools/workbench_archive.py",
                     "tools/workbench_regression.py", "tools/workbench_maintenance.py",
                     "tools/workbench_release.py", "tools/workbench_watch.py",
                     "tools/workbench_marketing.py", "tools/workbench_showcase.py", "tools/workbench_dependencies.py",
                     "tools/workbench_queue.py", "tools/workbench_analysis.py", "tools/workbench_ownership.py", "tools/workbench_evidence.py", "tools/workbench_recovery.py",
                     "tools/workbench_flow.py", "tools/workbench_metrics.py", "tools/ecosystem.py", "Invoke-MinecraftCheck.ps1",
                     "Invoke-MinecraftParity.ps1", "Invoke-WorkbenchJob.ps1", "tools/WorkbenchMemory.ps1",
                     "tools/playtest/sync_jar.py", "tools/playtest/world_recipe.py",
                     "tools/playtest/field_day.py", "tools/workbench_fixtures.py"]:
            destination = self.home / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(WORKSPACE / name, destination)
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        self.build = dict(kind="parity", mod="hammer", modId="hammer", revision="abc", dirty=None,
                          targets=[TARGET], resources=["checkout:hammer"])
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def put(self, **fields):
        with wb.database() as con:
            return queue.insert(con, dict(self.build, **fields))

    def get(self, key):
        with wb.database(True) as con:
            return queue.lookup(con, key)

    def step(self, *active):
        with wb.database() as con:
            return queue.admit(con, set(active))

    def command(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            queue.main(list(args))
        return output.getvalue().strip()

    def test_busy_commit_retries_only_the_write_and_rolls_back_on_exhaustion(self):
        key = self.put()
        with wb.database(True) as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM queue").fetchall()
            def release(*args, **kwargs):
                reader.rollback()
            with patch("builtins.print", side_effect=release) as waited, wb.receipt_write() as con:
                con.execute("PRAGMA busy_timeout=1")
                queue.save(con, queue.lookup(con, key), "RUNNING")
                wb.append(con, "parity", wb.now(), dict(queueId=key, dirty=False), "receipt")
            waited.assert_called_once()
            self.assertEqual(self.get(key)["state"], "RUNNING")
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM queue").fetchall()
            with patch.object(wb, "RETRY_WAIT_MS", 1), patch("builtins.print") as attempts:
                with self.assertRaises(sqlite3.OperationalError), wb.receipt_write() as con:
                    con.execute("PRAGMA busy_timeout=1")
                    queue.complete(con, queue.lookup(con, key), "FAIL")
                self.assertEqual(attempts.call_count, wb.COMMIT_RETRIES + 1)
            reader.rollback()
        self.assertEqual(self.get(key)["state"], "RUNNING")
        with wb.database(True) as con:
            self.assertFalse(list(wb.rows(con, "finish")))
        self.assertEqual(queue.run(recover_only=True)["interrupted"], [key])
        self.assertEqual(queue.run(recover_only=True)["interrupted"], [])
        with wb.database(True) as con:
            end, = wb.rows(con, "finish")
            self.assertEqual((end["id"], end["outcome"]), ("end-receipt", "INTERRUPTED"))

    def test_failed_worker_orphan_needs_both_leases_and_cannot_replace_a_finish(self):
        key = self.put()
        with wb.database() as con:
            queue.save(con, queue.lookup(con, key), "FAIL")
            for name in ("lost", "known"):
                wb.append(con, "parity", wb.now(), dict(queueId=key, dirty=False), name)
            wb.append(con, "finish", wb.now(), dict(outcome="FAIL"), "end-known")
        directory = queue.job_dir(key)
        directory.mkdir(parents=True)
        for lock in ("worker.lock", "launch.lock"):
            with queue.exclusive(directory / lock) as owner:
                self.assertTrue(owner)
                self.assertFalse(queue.run(recover_only=True)["interrupted"])
        self.assertEqual(queue.run(recover_only=True)["interrupted"], [key])
        self.assertFalse(queue.run(recover_only=True)["interrupted"])
        with wb.database(True) as con:
            self.assertEqual({r["id"]:r["outcome"] for r in wb.history(con)},
                             {"lost":"INTERRUPTED", "known":"FAIL"})

    def test_independent_work_bypasses_waiting_writer_and_desktop(self):
        first = self.put()
        second = self.put()
        other = self.put(resources=["checkout:frenchies"])
        client = self.put(resources=["checkout:workshop", "client"])
        visible = self.put(resources=["client"])
        isolated = self.put(resources=[])
        self.assertEqual(self.step()[0], [first, other, client, isolated])
        self.assertEqual(self.get(second)["state"], "QUEUED")
        self.assertEqual(self.get(visible)["state"], "QUEUED")
        queue.worker(first, "fail")
        self.assertEqual(self.step(client, other, isolated)[0], [second])
        self.assertEqual(self.get(visible)["state"], "QUEUED")
        queue.worker(client, "fail")
        self.assertEqual(self.step(second, other, isolated)[0], [visible])

    def test_superseded_before_dispatch_never_starts_a_worker(self):
        key = self.put(targets=["1.21.1-neoforge", TARGET])
        child = self.command("verify", key)
        self.assertEqual(self.get(child)["spec"]["target"], "1.21.1-neoforge")
        with patch.object(queue, "assert_pinned", side_effect=queue.Superseded("changed")), \
                patch.object(queue.subprocess, "Popen") as launch:
            self.assertEqual(queue.run(), {key: "SUPERSEDED", child: "BLOCKED"})
        launch.assert_not_called()
        self.assertEqual(self.get(key)["spec"]["revision"], "abc")

    def test_change_while_waiting_keeps_superseded_through_worker_cleanup(self):
        key = self.put()
        self.step()
        with wb.database() as con:
            wb.append(con, "parity", wb.now(), dict(queueId=key, dirty=False), "waiting")
        with patch.object(queue, "assert_pinned", side_effect=queue.Superseded("changed")), \
                self.assertRaises(queue.Superseded):
            queue.worker(key, "start")
        queue.worker(key, "fail")
        self.assertEqual(self.get(key)["state"], "SUPERSEDED")
        with wb.database(True) as con:
            self.assertEqual(next(wb.history(con))["outcome"], "SUPERSEDED")

    def test_failed_dependency_and_cancel_never_launch(self):
        parent = self.put()
        child = self.command("verify", parent, "--target", TARGET)
        cancelled = self.put()
        self.command("cancel", cancelled)
        self.assertEqual(self.step()[0], [parent])
        queue.worker(parent, "fail")
        self.assertEqual(self.step(), ([], [], [child]))
        self.assertEqual(self.get(child)["state"], "BLOCKED")
        self.assertEqual(self.get(cancelled)["state"], "CANCELLED")
        self.assertEqual(mcp.call("minecraft_history", {"kind": "queue", "mod": "hammer"})["total"], 3)
        replacement = self.command("retry", parent)
        rebound = self.command("retry", child, "--source", replacement)
        self.assertEqual(self.get(rebound)["spec"]["source"], replacement)
        self.assertEqual(self.get(rebound)["retryOf"], child)
        wrong = self.put(revision="changed")
        with wb.database() as con, self.assertRaises(ValueError):
            queue.retry(con, self.get(child), wrong)
        with self.assertRaises(ValueError):
            mcp.call("minecraft_history", {"kind": "queue", "command": "run"})

    def test_interrupted_attempt_closes_only_matching_open_parity(self):
        key = self.put()
        self.step()
        with wb.database() as con:
            for queue_id in (key, None):
                wb.append(con, "parity", wb.now(), dict(queueId=queue_id, dirty=False))
        self.assertEqual(queue.run(recover_only=True)["interrupted"], [key])
        self.assertEqual(queue.run(recover_only=True)["interrupted"], [])
        with wb.database(True) as con:
            self.assertEqual({r["queueId"]: r["outcome"] for r in wb.history(con)},
                             {key: "INTERRUPTED", None: "OPEN"})
        retry = self.command("retry", key)
        self.assertNotEqual(retry, key)
        self.assertEqual(self.get(retry)["retryOf"], key)
        self.assertEqual(self.get(retry)["state"], "QUEUED")
        self.assertEqual(self.get(key)["state"], "INTERRUPTED")
        with self.assertRaises(ValueError):
            queue.worker(key, "load")

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_recovery_respects_worker_lease_until_process_exit(self):
        key = self.put()
        self.step()
        directory = queue.job_dir(key)
        directory.mkdir(parents=True)
        script = """
        $ErrorActionPreference = 'Stop'
        $f = [IO.File]::Open("$pwd/worker.lock",'OpenOrCreate','ReadWrite','None')
        try {
            [IO.File]::WriteAllText("$pwd/ready",'')
            while (!(Test-Path ./exit)) { Start-Sleep -Milliseconds 50 }
        } finally { $f.Dispose() }
        """
        process = subprocess.Popen(["pwsh", "-NoProfile", "-Command", script], cwd=directory)
        try:
            deadline = time.monotonic() + 15
            while not (directory / "ready").exists() and time.monotonic() < deadline:
                self.assertIsNone(process.poll())
                time.sleep(.05)
            self.assertTrue((directory / "ready").exists())
            self.assertEqual(queue.run(True)["interrupted"], [])
            self.assertEqual(self.get(key)["state"], "WAITING")
        finally:
            (directory / "exit").touch()
            process.wait(timeout=10)
        self.assertEqual(queue.run(True)["interrupted"], [key])

    def test_artifacts_and_saves_are_pinned_and_private(self):
        build = self.home / "checkout"
        libs = build / "versions" / TARGET / "build/libs"
        libs.mkdir(parents=True)
        (build / "gradle.properties").write_text("mod_version=1")
        source = libs / "hammer-26.3-fabric-1.jar"
        with zipfile.ZipFile(source, "w") as jar:
            jar.writestr("fabric.mod.json", '{"id":"hammer","version":"1"}')
        self.build["checkout"] = str(build)
        with patch.object(queue, "assert_pinned"):
            artifacts = queue.store_artifacts(self.build)
            self.assertEqual(queue.store_artifacts(self.build), artifacts)
        cached = queue.artifact_path(digest(source))
        source.write_bytes(b"later build")
        parent = dict(id="a"*32, spec=self.build, state="PASS", artifacts=artifacts)
        archive = queue.baseline(dict(target=TARGET, modId="hammer"))
        archive.parent.mkdir(parents=True)
        from playtest.field_day import resolve
        recipe = resolve("26.3", "fabric", {"hammer", "fabric-api"})
        jars = {source.name: digest(cached), "fabric-api.jar": "0"*128}
        recipe.update(checks={"hammer": "station"}, functions=["practice:kits"],
                      installedJars=sorted(jars), jarSha512=jars)
        with zipfile.ZipFile(archive, "w") as world:
            world.writestr(recipe["name"] + "/level.dat", b"initial")
            world.writestr(recipe["name"] + "/world-recipe.json", json.dumps(recipe))
        spec = queue.consumer(parent, "prepare", TARGET)
        def prepare(letter):
            result = queue.materialize(dict(id=letter*32, spec=spec), parent)
            return Path(result["gameDir"])
        one = prepare("b")
        (one / "saves/Field Day/level.dat").write_bytes(b"mutated")
        (one / "mods" / source.name).write_bytes(b"changed")
        two = prepare("c")
        self.assertEqual((two / "saves/Field Day/level.dat").read_bytes(), b"initial")
        self.assertEqual(digest(two / "mods" / source.name), digest(cached))
        archive.write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "baseline changed"):
            prepare("d")
        cached.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "hash"):
            prepare("e")
        with self.assertRaises(ValueError):
            queue.consumer(parent, "verify", "26.3-neoforge")

    def test_frenchie_swim_and_travel_select_existing_fixtures(self):
        root = self.home.parent / "frenchies/main"
        root.mkdir(parents=True)
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                           cwd=root, env=self.env, check=True)
        git("init", "-q", "-b", "main")
        (root / "gradle.properties").write_text("mod_id=frenchies\nmod_version=1")
        for version in wb.ecosystem.supported_games():
            for loader in ("fabric", "neoforge"):
                target = root / "versions" / f"{version}-{loader}"
                target.mkdir(parents=True)
                (target / "gradle.properties").write_text("minecraft_version=" + version)
        src = root / "src"
        src.mkdir()
        fixtures = {"SwimPoseTest", "AdventureSwimPlaytest", "SwimClient", "CompanionWhistleTests",
                    "LifecycleMatrixTests"}
        for name in fixtures:
            (src / (name + ".java")).write_text("fixture")
        git("add", ".")
        git("commit", "--no-gpg-sign", "-qm", "initial")
        def plan(scope="Full"):
            return mcp.call("minecraft_regression_plan", {"mod":"frenchies", "scope":scope})
        with patch.dict(os.environ, self.env, clear=True):
            (root / "swim.md").write_text("SwimPose.java")
            self.assertEqual(plan()["checks"], [])
            (src / "SwimPose.java").write_text("pose")
            (src / "CompanionRoster.java").write_text("travel")
            checks = {c["fixture"]:c for c in plan()["checks"]}
            self.assertEqual(set(checks), fixtures)
            self.assertTrue(all(c["sources"] for c in checks.values()))
            self.assertEqual(checks["SwimClient"]["targets"],
                             [v+"-neoforge" for v in wb.ecosystem.supported_games()])
            iteration = plan("Iterate")
            self.assertEqual(iteration["targets"], ["1.21.1-neoforge"])
            swim, = (case for case in iteration["checks"] if case["fixture"] == "SwimClient")
            self.assertEqual(swim["targets"], ["1.21.1-neoforge"])
            self.assertFalse(any("SwimClient" in gap for gap in iteration["gaps"]))
            (src / "AdventureSwimPlaytest.java").unlink()
            self.assertTrue(any("Locate or author AdventureSwimPlaytest" in gap for gap in plan()["gaps"]))

    def test_input_drift_and_registration(self):
        root = self.home.parent / "hammer/main"
        root.mkdir(parents=True)
        (root / "gradle.properties").write_text("mod_id=hammer\nmod_version=1")
        for game in wb.ecosystem.supported_games():
            for loader in ("fabric", "neoforge"):
                folder = root / "versions" / f"{game}-{loader}"
                folder.mkdir(parents=True)
                (folder / "gradle.properties").write_text("minecraft_version=" + game)
        def git(*args):
            subprocess.run(["git", *args], cwd=root, env=self.env, check=True)
        git("init", "-q", "-b", "main")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--no-gpg-sign", "-qm", "fixture")
        with patch.dict(os.environ, self.env, clear=True):
            spec = queue.build_spec("hammer", "main", "Iterate", True)
            queue.assert_pinned(spec)
            (root / "src").mkdir()
            (root / "src/HammerMiningGameTests.java").write_text("fixture")
            (root / "unmapped.txt").write_text("inspect me")
            plan = mcp.call("minecraft_regression_plan", {"mod":"hammer", "scope":"Full"})
            self.assertEqual(set(plan["targets"]), {f"{game}-{loader}" for game in wb.ecosystem.supported_games()
                                                    for loader in ("fabric", "neoforge")})
            self.assertEqual(plan["base"], spec["revision"])
            self.assertEqual(plan["world"]["stations"], ["hammer"])
            self.assertEqual(plan["checks"][0]["sources"], ["src/HammerMiningGameTests.java"])
            self.assertIn("unmapped.txt", plan["unmapped"])
            for args in ({"base":"--help"}, {"branch":"../elsewhere"}, {"command":"run"}):
                with self.assertRaises(ValueError):
                    mcp.call("minecraft_regression_plan", dict(mod="hammer", **args))
            self.assertFalse(wb.DB.exists())
            git("add", ".")
            def commit(message):
                git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--no-gpg-sign", "-qm", message)
            commit("Add mining fixture")
            feature = wb.ecosystem.git(root, "rev-parse", "HEAD")
            (root / "gradle.properties").write_text("mod_id=hammer\nmod_version=2")
            git("add", "gradle.properties")
            commit("Bump patch\n\nMinecraft-Patch-For: " + feature)
            plan = mcp.call("minecraft_regression_plan", {"mod":"hammer"})
            self.assertEqual(plan["base"], spec["revision"])
            self.assertEqual(plan["checks"][0]["fixture"], "HammerMiningGameTests")
            explicit = mcp.call("minecraft_regression_plan", {"mod":"hammer", "base":feature})
            self.assertEqual(explicit["checks"], [])
            with self.assertRaises(ValueError):
                queue.build_spec("hammer", "feature/missing", "Full", True)
            (root / "draft").write_text("abc")
            with self.assertRaises(ValueError):
                queue.assert_pinned(spec)
            dirty = queue.build_spec("hammer", "main", "Iterate", True)
            (root / "draft").write_text("xyz")
            with self.assertRaises(ValueError):
                queue.assert_pinned(dirty)

    def test_unchanged_poll_releases_reservation_without_exclusive_commit(self):
        key = self.put()
        self.assertEqual(self.step()[0], [key])
        with wb.database(True) as reader, wb.database() as writer:
            reader.execute("BEGIN")
            self.assertEqual(queue.lookup(reader, key)["state"], "WAITING")
            writer.execute("PRAGMA busy_timeout=50")
            self.assertEqual(queue.admit(writer, {key}), ([], [], []))
            writer.commit()
        self.assertEqual(self.get(key)["state"], "WAITING")

    @unittest.skipUnless(shutil.which("pwsh") and os.name == "nt", "Windows launcher")
    def test_launcher_job_id_cannot_shadow_parity_receipt(self):
        # Exercise PowerShell dynamic scope without launching Gradle.
        (self.home / "Invoke-MinecraftCheck.ps1").write_text(
            "param($JobId,$Kind,$GradleTarget,$Checkout,$Run)\n& $Run")
        (self.home / "tools/ecosystem.py").write_text(
            """print('{"tasks":["test"],"targets":["26.3-fabric"]}')""")
        (self.home / "tools/workbench.py").write_text(
            'import sys\nif "begin" in sys.argv: print("parity-id")')
        (self.home / "tools/workbench_queue.py").write_text("")
        (self.home / "tools/workbench_metrics.py").write_text(
            'import sys,pathlib\npathlib.Path("observed").write_text(sys.argv[1])')
        (self.home / "gradlew.bat").write_text("@exit /b 0")
        reports = self.home / "versions/26.3-fabric/build/test-results/test"
        reports.mkdir(parents=True)
        (reports / "TEST-case.xml").write_text('<testsuite tests="1" skipped="0"/>')
        for options in ([], ["-QueueId", "a"*32]):
            subprocess.run(["pwsh", "-NoProfile", "-File", "Invoke-MinecraftParity.ps1",
                            "-Checkout", ".", *options], cwd=self.home, check=True, capture_output=True)
            observed = self.home / "observed"
            self.assertEqual(observed.read_text(), "parity-id")
            observed.unlink()

    def test_empty_queue_and_single_dispatcher(self):
        self.assertEqual(queue.run(), {})
        with queue.exclusive(wb.DATA / "dispatch.lock") as held:
            self.assertTrue(held)
            with self.assertRaisesRegex(ValueError, "dispatch.lock"):
                with queue.turn(wb.DATA / "dispatch.lock", timeout=0):
                    self.fail("two owners")
            from concurrent.futures import ThreadPoolExecutor
            pool = ThreadPoolExecutor(1)
            self.addCleanup(pool.shutdown)
            waiting = pool.submit(queue.run)
            self.assertFalse(waiting.done())
        self.assertEqual(waiting.result(timeout=8), {})

    def test_other_dispatcher_preserves_starting_worker_and_admits_independent_job(self):
        key = self.put()
        self.assertEqual(self.step()[0], [key])
        directory = queue.job_dir(key)
        directory.mkdir(parents=True)
        with queue.exclusive(directory / "launch.lock"):
            self.assertEqual(queue.run(True)["interrupted"], [])
            other = self.put(mod="frenchies", resources=["checkout:frenchies"])
            self.assertEqual(self.step()[0], [other])
            self.assertEqual(self.get(key)["state"], "WAITING")
        self.assertIn(key, queue.run(True)["interrupted"])

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_real_worker_retries_interrupted_copy_in_fresh_directory(self):
        parent = self.put()
        jar = self.home / "hammer-26.3-fabric-1.jar"
        with zipfile.ZipFile(jar, "w") as archive:
            archive.writestr("fabric.mod.json", '{"id":"hammer","version":"1"}')
        cached = queue.artifact_path(digest(jar))
        cached.parent.mkdir()
        shutil.copyfile(jar, cached)
        with wb.database() as con:
            queue.save(con, queue.lookup(con, parent), "PASS",
                       artifacts={TARGET: dict(name=jar.name, sha512=digest(jar))})
        old = self.command("verify", parent, "--target", TARGET)
        self.step()
        queue.worker(old, "start", 40)
        partial = queue.job_dir(old) / "game/mods"
        partial.mkdir(parents=True)
        (partial / "partial").write_text("preserved")
        self.assertEqual(queue.run(True)["interrupted"], [old])
        new = self.command("retry", old)
        result = queue.run()
        self.assertEqual(result, {new: "PASS"}, Path(self.get(new)["log"]).read_text(errors="replace"))
        self.assertEqual(self.get(old)["lockSeconds"], .04)
        self.assertEqual((partial / "partial").read_text(), "preserved")
        self.assertEqual(digest(Path(self.get(new)["gameDir"]) / "mods" / jar.name), digest(jar))
        cached.write_bytes(b"corrupt")
        failure = self.command("verify", parent, "--target", TARGET)
        self.assertEqual(queue.run(), {failure: "FAIL"})
        self.assertIn("hash or mod ID mismatch", Path(self.get(failure)["log"]).read_text(errors="replace"))

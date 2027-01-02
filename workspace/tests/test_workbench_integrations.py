import json
from contextlib import nullcontext
import sqlite3
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import workbench as wb
import workbench_integrations as checks


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = base / "workspace"
        self.home.mkdir()
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        registry = json.loads((ROOT / "ecosystem.json").read_bytes())
        registry["officialProviders"]["store"] = ["maven:project"]
        registry["providerTargets"]["store"] = {"neoforge": list(wb.ecosystem.supported_games())}
        registry["integrations"]["workshop-storage"].update(providers=["store"], standaloneTests=["no_mod"])
        (self.home / "ecosystem.json").write_text(json.dumps(registry))
        self.projects, self.contracts = wb.catalog()
        self.specs = {}
        self.games = list(wb.ecosystem.supported_games())
        self.targets = [v+"-"+loader for v in self.games for loader in ("fabric", "neoforge")]
        for mod, project in self.projects.items():
            if project["kind"] != "mod":
                continue
            folder = base / project["checkout"]
            (folder / "gradle").mkdir(parents=True)
            pins = {"schemaVersion": 1, "aliases": {}, "providers": {"store": {"tests": ["spend"]}},
                    "versions": {v: {"store": {"neoforge": ["maven:project:1"], "api": ["compile"]}}
                                 for v in self.games}}
            (folder / "gradle/providers.json").write_text(json.dumps(pins))
            project["targets"] = self.targets
            self.specs[mod] = dict(checkout=str(folder), revision="a"*40, dirty=None, targets=self.targets)
        self.enterContext(patch.object(wb, "catalog", return_value=(self.projects, self.contracts)))
        self.enterContext(patch.object(checks.queue, "build_spec", side_effect=lambda m,*a: self.specs[m]))
        self.enterContext(patch.object(checks, "java_environment", return_value={}))
        self.enterContext(patch.object(checks.queue, "assert_pinned"))
        # These tests supply a synthetic provider tree. Git isolation is exercised with real repos in ChangeTests.
        self.enterContext(patch.object(checks, "private_checkouts", side_effect=lambda paths, *_: nullcontext(paths)))
        self.launch = self.enterContext(patch.object(checks.subprocess, "run"))
        self.scope = dict(suite="workshop-storage", target="26.3-neoforge")

    def test_per_repo_leases_and_paired_runs(self):
        wb.DATA.mkdir(exist_ok=True)
        with checks.integration_lease(["hammer"], "feature/shared") as held:
            self.assertTrue(held)
            with checks.integration_lease(["frenchies"], "feature/shared") as other:
                self.assertTrue(other)
            with checks.integration_lease(["frenchies", "HAMMER"], "Feature/Shared") as paired:
                self.assertFalse(paired)
            with checks.integration_lease(["frenchies"], "feature/shared") as released:
                self.assertTrue(released)
            with checks.integration_lease(["hammer"], "feature/shared") as duplicate:
                self.assertFalse(duplicate)

    def test_checkout_cleanup_changes_only_combined_checks(self):
        storage = checks.runner_inputs("providers", "workshop-storage")
        combined = checks.runner_inputs("combined", "companions")
        source = Path(checks.private.__file__)
        original = checks.source_digest
        with patch.object(checks, "source_digest", side_effect=lambda p: "changed" if p == source else original(p)):
            self.assertEqual(storage, checks.runner_inputs("providers", "workshop-storage"))
            self.assertNotEqual(combined, checks.runner_inputs("combined", "companions"))
        self.assertIn("workbench_storage.py", storage)
        self.assertIn("Invoke-WorkbenchProviders.ps1", storage)
        self.assertNotIn("workbench_storage.py", combined)
        file = self.home / "sample.py"
        file.write_bytes(b"control\n")
        before = original(file)
        file.write_bytes(b"control\r\n")
        self.assertEqual(before, original(file))
        file.write_bytes(b"changed\n")
        self.assertNotEqual(before, original(file))

    def test_locked_commit_retries_receipt_without_launching_again(self):
        # A real read transaction allows the insert and holds up COMMIT.
        reader = None
        connect = sqlite3.connect
        def launch(cmd, **kwargs):
            nonlocal reader
            out = Path(cmd[cmd.index("-Evidence")+1])
            out.mkdir()
            (out / "result.json").write_text(json.dumps(dict(status="passed", target="26.3-neoforge",
                    providers={"store":"1.0"}, tests=["spend"], absentTests=["no_mod"],
                    builds={"absent":"a"*64,"present":"a"*64}, order=["absent","present"])))
            reader = connect(wb.DB)
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM events").fetchall()
        self.launch.side_effect = launch
        with patch.object(sqlite3, "connect", side_effect=lambda *a, **kw: connect(*a, **{**kw, "timeout":0.02})), \
                patch.object(checks.time, "sleep", side_effect=lambda _: reader.close()) as delay:
            result = checks.integrations(**self.scope, run=True)
        self.assertTrue(result["passed"])
        delay.assert_called_once()
        self.launch.assert_called_once()
        with wb.database(True) as con:
            self.assertEqual([r["status"] for r in wb.rows(con, "integration")], ["PASS", "RUNNING"])

    def test_ambiguous_commit_reuses_event_ids_for_combined_receipts(self):
        row = checks.integrations(suite="companions", target="26.3-fabric")["items"][0]
        row.update(status="PASS", log="attempt/run.log", evidence="archived.json", sha256="a"*64)
        writer = checks._write_receipts
        def write_then_busy(*args):
            writer(*args)
            if write.call_count == 1:
                error = sqlite3.OperationalError("busy")
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
        with patch.object(checks, "_write_receipts", side_effect=write_then_busy) as write, \
                patch.object(checks, "verify_evidence") as verify, patch.object(checks.time, "sleep"):
            checks.save(row, self.contracts, self.specs)
        verify.assert_called_once()
        self.assertEqual(write.call_count, 2)
        with wb.database(True) as con:
            self.assertEqual(len(list(wb.rows(con, "integration"))), 1)
            self.assertEqual(len(list(wb.rows(con, "ecosystem"))), 2)

    def test_retry_refuses_changed_receipt_or_inputs_and_permanent_errors(self):
        evidence = self.home / "result.json"
        raw = checks.integrations(**self.scope)["items"][0]
        busy = sqlite3.OperationalError("busy")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        writer = checks._write_receipts
        for change in ("inputs", "file"):
            evidence.write_text("original")
            row = dict(raw, status="PASS", evidence=str(evidence), sha256=checks.digest(evidence))
            def locked(*args):
                if args[0]["status"] == "FAIL":
                    return writer(*args)
                if change == "file":
                    evidence.write_text("different")
                else:
                    checks.queue.assert_pinned.side_effect = ValueError("changed")
                raise busy
            with patch.object(checks, "_write_receipts", side_effect=locked), patch.object(checks.time, "sleep"):
                checks.save(row, self.contracts, self.specs)
            checks.queue.assert_pinned.side_effect = None
            self.assertEqual(row["status"], "FAIL")
        with wb.database(True) as con:
            self.assertEqual([r["status"] for r in wb.rows(con, "integration")], ["FAIL", "FAIL"])
        for error, expected in ((sqlite3.OperationalError("disk full"), 1), (busy, 3)):
            with patch.object(checks, "_write_receipts", side_effect=error) as write, \
                    patch.object(checks.time, "sleep"), self.assertRaises(sqlite3.OperationalError):
                checks.save(row, self.contracts, self.specs)
            self.assertEqual(write.call_count, expected)

    def wrapper(self, mod, version="9.8.1"):
        folder = Path(self.specs[mod]["checkout"])
        props = folder / "gradle/wrapper/gradle-wrapper.properties"
        props.parent.mkdir(exist_ok=True)
        props.write_text(f"distributionUrl=https\\://services.gradle.org/distributions/gradle-{version}-bin.zip\n")
        return checks.wrapper_lock(folder)

    def test_wrapper_access_denial_blocks_only_same_cache_for_one_batch(self):
        self.enterContext(patch.dict(checks.os.environ, GRADLE_USER_HOME=str(self.home / "gradle cache"),
                                     GRADLE_OPTS="", JAVA_OPTS="", JAVA_TOOL_OPTIONS="", _JAVA_OPTIONS="",
                                     JDK_JAVA_OPTIONS=""))
        lock = self.wrapper("builders-workshop")
        self.assertEqual(lock.parent.name, "a2l6ltp3k1vth6lwipzm5p2jp")
        self.wrapper("florafauna")
        def denied(args, **kwargs):
            kwargs["stdout"].write((f'Exception in thread "main" java.io.FileNotFoundException: {lock} '
                                    '(Access is denied)\n\tat org.gradle.wrapper.GradleWrapperMain.main(SourceFile:67)\n').encode())
            raise checks.subprocess.CalledProcessError(1, args)
        self.launch.side_effect = denied
        result = checks.integrations(suite="workshop-storage", run=True)
        self.assertFalse(result["passed"])
        targets = [r for r in result["items"] if r["status"] != "UNAVAILABLE"]
        self.assertEqual([r["status"] for r in targets], ["FAIL"] + ["BLOCKED"] * (len(targets)-1))
        self.assertEqual(targets[0]["failure"], "Gradle wrapper lock access denied")
        self.assertIn(Path(targets[0]["log"]).parent.name, targets[1]["reason"])
        self.launch.assert_called_once()
        with wb.database(True) as con:
            self.assertEqual([r["status"] for r in wb.rows(con, "integration")], ["FAIL", "RUNNING"])
        # The next batch must retry and a gameplay assertion cannot cancel other tests.
        def assertion(args, **kwargs):
            kwargs["stdout"].write(b" - workshop:store: failed on tick 7\n")
            raise checks.subprocess.CalledProcessError(1, args)
        self.launch.side_effect = assertion
        retry = checks.integrations(suite="workshop-storage", run=True, retry=True)
        self.assertEqual(self.launch.call_count, len(targets) + 1)
        self.assertTrue(all(r.get("failure") == "workshop:store at tick 7" for r in retry["items"]
                            if r["status"] != "UNAVAILABLE"))

        combined = checks.integrations(suite="companions", target="26.3-fabric")["items"][0]
        blocked = {lock: "original"}
        def dispatch():
            return checks.dispatch(combined, self.specs, self.contracts, True, set(), blocked)
        self.assertEqual(dispatch()["status"], "BLOCKED")
        with patch.dict(checks.os.environ, GRADLE_USER_HOME=str(self.home / "other")):
            self.assertEqual(dispatch()["status"], "FAIL")
        self.wrapper("florafauna", "9.8.2")
        self.assertEqual(dispatch()["status"], "FAIL")

    def test_unrelated_file_errors_do_not_block_a_wrapper(self):
        path = self.home / "gradle-9.8.1-bin.zip.lck"
        log = self.home / "error.log"
        line = f'Exception in thread "main" java.io.FileNotFoundException: {path} (Access is denied)\n'
        log.write_text(line)
        self.assertFalse(checks.denied_wrapper_lock(log, path))
        log.write_text(line + "  at org.gradle.wrapper.GradleWrapperMain.main(SourceFile:67)\n")
        self.assertFalse(checks.denied_wrapper_lock(log, self.home / "other.zip.lck"))

    def test_failure_marker_does_not_expose_raw_log(self):
        log = self.home / "test.log"
        log.write_text(" - frenchies:agility: private diagnostic on tick 51\n")
        self.assertEqual(checks.failure_marker(log), "frenchies:agility at tick 51")
        log.write_text("Failed playtests: mininglight phase 1. Logs: private")
        self.assertEqual(checks.failure_marker(log), "mininglight phase 1")

    def test_compiler_failure_rechecks_pins_and_keeps_generated_source(self):
        root = Path(self.specs["builders-workshop"]["checkout"])
        source = root / "versions/26.3-neoforge/build/generated/stonecutter/main/java/BrushService.java"
        source.parent.mkdir(parents=True)
        source.write_text("class BrushService {}")

        def compiler(args, **kwargs):
            self.assertEqual(kwargs["stderr"], checks.subprocess.STDOUT)
            kwargs["stdout"].write(f"{source}:142: error: cannot find symbol\n".encode())
            raise checks.subprocess.CalledProcessError(2, args)

        self.launch.side_effect = compiler
        for error, expected in [(None, "FAIL"), (checks.queue.Superseded("moved"), "SUPERSEDED"),
                                (OSError("Git unavailable"), "FAIL")]:
            checks.queue.assert_pinned.side_effect = [None, error]
            row = checks.integrations(**self.scope, run=True, fresh=True)["items"][0]
            self.assertEqual((row["status"], row["exitCode"]), (expected, 2))
            self.assertEqual(row["generatedSource"]["sha256"], checks.digest(source))
            self.assertEqual(row["generatedSource"]["line"], 142)
            self.assertIn("cannot find symbol", Path(row["log"]).read_text())
            self.assertEqual("pinError" in row, isinstance(error, OSError))
        self.assertEqual(checks.queue.assert_pinned.call_count, 6)
        outside = root / "Secret.java"
        outside.write_text("not generated")
        log = self.home / "other.log"
        log.write_text(f"{outside}:10: error: missing")
        self.assertIsNone(checks.generated_source(log, {"mod": root}, self.scope["target"]))

    def test_superseded_inputs_never_count_as_assertions_or_dispatch_dependents(self):
        checks.queue.assert_pinned.side_effect = checks.queue.Superseded("revision changed")
        result = checks.integrations(suite="workshop-storage", run=True)
        self.assertFalse(result["passed"])
        applicable = [r for r in result["items"] if r["status"] != "UNAVAILABLE"]
        self.assertEqual(applicable[0]["status"], "SUPERSEDED")
        self.assertIn("revisions", applicable[0])
        self.assertTrue(all(r["status"] == "BLOCKED" for r in applicable[1:]))
        self.launch.assert_not_called()

    def test_interrupted_launcher_needs_an_explicit_retry(self):
        self.launch.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            checks.integrations(**self.scope, run=True)
        self.assertEqual(checks.integrations(**self.scope, run=True)["items"][0]["status"], "INTERRUPTED")
        self.launch.assert_called_once()
        self.launch.side_effect = None
        self.assertEqual(checks.integrations(**self.scope, run=True, retry=True)["items"][0]["status"], "FAIL")

    def test_vanished_integration_owner_is_interrupted_without_rewriting_history(self):
        row = checks.integrations(**self.scope)["items"][0]
        checks.save(dict(row, status="RUNNING", runnerPid=451), self.contracts)
        for gone, status in [(False, "RUNNING"), (True, "INTERRUPTED")]:
            with patch.object(wb, "launcher_exited", return_value=gone):
                result = checks.integrations(**self.scope)
                self.assertEqual(result["items"][0]["status"], status)
                self.assertFalse(result["passed"])
        with wb.database(True) as con:
            self.assertEqual(next(wb.rows(con, "integration"))["status"], "RUNNING")

    def test_stale_checkout_blocks_dependent_rows_only(self):
        checks.queue.assert_pinned.side_effect = ValueError("changed")
        rows = checks.integrations(suite="workshop-storage", run=True)["items"]
        supported = [r for r in rows if r["status"] != "UNAVAILABLE"]
        self.assertEqual([r["status"] for r in supported], ["FAIL"] + ["BLOCKED"] * (len(supported)-1))
        checks.queue.assert_pinned.assert_called_once()
        self.launch.assert_not_called()
        with patch.object(checks, "execute", return_value={"status":"PASS"}) as run:
            checks.dispatch({"mods":["hammer"], "mod":"hammer"}, self.specs, [], True, {"builders-workshop"}, {})
            run.assert_called_once()

    def test_runner_newlines_only_are_ignored(self):
        module = self.home / "runner.py"
        def key(source):
            module.write_bytes(source)
            with patch.object(checks, "__file__", str(module)):
                return checks.integrations(**self.scope)["items"][0]["key"]

        lf = key(b"first\nsecond\n")
        self.assertEqual(lf, key(b"first\r\nsecond\r\n"))
        self.assertNotEqual(lf, key(b"first\nchanged\n"))
        path = Path(self.specs["builders-workshop"]["checkout"]) / "gradle/providers.json"
        path.write_bytes(path.read_bytes().replace(b"maven:project:1", b"maven:project:2"))
        self.assertNotEqual(lf, key(b"first\nsecond\n"))

    def test_combined_logs_survive_retirement_and_are_checked_on_reuse(self):
        scope = dict(suite="companions", target="26.3-fabric")
        owner = Path(self.specs["florafauna"]["checkout"])
        other = Path(self.specs["hammer"]["checkout"])
        paths = [owner / "server.log", owner / "phase-1.log", owner / "phase-2.log", other / "phase-1.log"]
        for i, path in enumerate(paths):
            path.write_bytes(f"phase {i}\r\n".encode())
        versions = {self.projects[m]["modId"]: "1" for m in self.specs}
        def success(cmd, **kwargs):
            evidence = Path(cmd[cmd.index("-EvidencePath")+1])
            def phase(logs):
                return dict(status="passed", providers=versions, logs=list(map(str, logs)))
            evidence.write_text(json.dumps(dict(status="passed", minecraft="26.3", loader="fabric",
                preparationLogs=[str(paths[0])], scenarios={"companions":phase(paths[1:3]),
                "shared-wheels":phase(paths[3:])})))
        self.launch.side_effect = success
        row = checks.integrations(**scope, run=True)["items"][0]
        self.assertEqual(row["status"], "PASS", row)
        archive = Path(row["evidence"])
        logs = [Path(p) for group in checks.log_groups(checks.read(archive)) for p in group]
        self.assertEqual(len(set(logs)), 4)
        for original, saved in zip(paths, logs):
            self.assertEqual(saved.parent, archive.parent / "logs")
            self.assertEqual(saved.read_bytes(), original.read_bytes())
            original.unlink()
        self.assertTrue(checks.integrations(**scope, run=True)["passed"])
        self.launch.assert_called_once()
        def coverage():
            with wb.database(readonly=True) as con:
                records = list(wb.rows(con, "ecosystem"))
            return [r["status"] for r in wb.matrix(self.projects, self.contracts, row["revisions"], records)
                    if r["target"] == row["target"] and r["check"] in row["required"]]
        self.assertEqual(coverage(), ["PASS", "PASS"])
        logs[0].unlink()
        self.assertEqual(coverage(), ["STALE", "STALE"])
        self.assertEqual(checks.integrations(**scope)["items"][0]["status"], "PENDING")

    def test_preview(self):
        result = checks.integrations()
        self.assertEqual(len(result["items"]), len(self.targets)*5)
        self.assertFalse(result["passed"])
        self.assertFalse(wb.DB.exists())
        self.launch.assert_not_called()
        item = checks.integrations(suite="workshop-storage", target="26.3-fabric")["items"][0]
        self.assertEqual(item["status"], "UNAVAILABLE")
        self.assertEqual(item["pins"], {})
        with self.assertRaises(ValueError):
            checks.integrations(target="26.3-forge")

    def test_development_reuse_keeps_original_identity_and_newer_failure(self):
        old = checks.integrations(**self.scope)["items"][0]
        evidence = self.home / "receipt"
        evidence.write_text("pass")
        prior = dict(old, status="PASS", sha256=checks.digest(evidence), evidence=str(evidence))
        with wb.database() as con:
            wb.append(con, "integration", wb.now(), prior)
        self.specs["builders-workshop"].update(revision="b"*40)
        with patch("workbench_policy.equivalent", return_value=lambda rev: True):
            row = checks.integrations(**self.scope, development=True)["items"][0]
            self.assertEqual(row["status"], "PASS")
            self.assertEqual(row["reusedRevisions"], old["revisions"])
            self.assertFalse(checks.integrations(**self.scope)["passed"])
            evidence.write_text("changed")
            self.assertFalse(checks.integrations(**self.scope, development=True)["passed"])
            with wb.database() as con:
                wb.append(con, "integration", wb.now(), dict(prior, status="FAIL"))
            self.assertEqual(checks.integrations(**self.scope, development=True)["items"][0]["status"], "FAIL")
            with patch.object(checks, "runner_inputs", return_value={"tool": "changed"}):
                self.assertEqual(checks.integrations(**self.scope, development=True)["items"][0]["status"], "PENDING")

    def test_unofficial_or_unpinned_provider_is_blocked_before_launch(self):
        path = Path(self.specs["builders-workshop"]["checkout"]) / "gradle/providers.json"
        data = json.loads(path.read_bytes())
        for pin in ("maven:community-port:1", "maven:project:1.+", "maven:project:latest.release"):
            data["versions"]["26.3"]["store"]["neoforge"] = [pin]
            path.write_text(json.dumps(data))
            row = checks.integrations(**self.scope, run=True)["items"][0]
            self.assertEqual(row["status"], "BLOCKED")
        self.launch.assert_not_called()

    def test_missing_pin_cannot_silently_disable_supported_feature(self):
        path = Path(self.specs["builders-workshop"]["checkout"]) / "gradle/providers.json"
        data = json.loads(path.read_bytes())
        data["versions"]["26.3"]["store"] = dict(fabric=["maven:project:1"])
        path.write_text(json.dumps(data))
        for loader in ("fabric", "neoforge"):
            row = checks.integrations(suite="workshop-storage", target="26.3-"+loader, run=True)["items"][0]
            self.assertEqual(row["status"], "BLOCKED")
        self.launch.assert_not_called()

    def test_unavailable_is_a_clean_skip_and_keeps_the_standalone_mod(self):
        result = checks.integrations(suite="workshop-storage", target="26.3-fabric", run=True)
        self.assertTrue(result["skipped"])
        self.assertFalse(result["passed"])
        self.assertTrue(result["items"][0]["standalone"])
        self.assertEqual(result["items"][0]["hidden"], ["store"])
        self.launch.assert_not_called()

    def test_fresh_required_and_current(self):
        def run(*args):
            return checks.integrations(**self.scope, run=True, **dict(args))["items"][0]
        self.assertEqual(run()["status"], "FAIL")  # successful process, missing report
        self.assertEqual(run()["status"], "FAIL")
        self.launch.assert_called_once()

        def success(cmd, **kwargs):
            out = Path(cmd[cmd.index("-Evidence")+1])
            out.mkdir()
            (out / "result.json").write_text(json.dumps(dict(status="passed", target="26.3-neoforge",
                    providers={"store":"1.0"}, tests=["spend"], absentTests=["no_mod"],
                    builds={"absent":"a"*64,"present":"a"*64}, order=["absent","present"])))
        self.launch.side_effect = success
        passed = run(("retry", True))
        self.assertEqual(passed["status"], "PASS")
        self.assertEqual(run()["status"], "PASS")
        self.assertEqual(self.launch.call_count, 2)
        self.specs["builders-workshop"]["revision"] = "b"*40
        self.assertEqual(checks.integrations(**self.scope)["items"][0]["status"], "PENDING")
        self.specs["builders-workshop"]["revision"] = "a"*40
        Path(passed["evidence"]).write_text("{}")
        self.assertEqual(checks.integrations(**self.scope)["items"][0]["status"], "PENDING")

    def test_provider_mismatch(self):
        row = checks.integrations(**self.scope)["items"][0]
        result = dict(status="passed", target="26.3-neoforge", providers={"store":"1"}, tests=["spend"],
                      absentTests=["no_mod"], builds={"absent":"a"*64,"present":"a"*64}, order=["absent","present"])
        self.assertEqual(checks.validate(row, result)["buildSha256"], "a"*64)
        for key, value in [("target","26.3-fabric"), ("tests",["other"]), ("providers",{}),
                           ("providers",{"store":""}), ("absentTests",[]), ("absentTests",["unrelated"]),
                           ("order",["present","absent"]), ("builds",{}),
                           ("builds",{"absent":"a"*64,"present":"b"*64})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                checks.validate(row, dict(result, **{key:value}))

    def test_combined(self):
        row = checks.integrations(mod="hammer", target="26.3-fabric")["items"][0]
        self.assertEqual(set(row["mods"]), set(self.specs))
        phase = dict(status="passed", providers={name:"1" for name in row["loaded"]}, logs=[__file__])
        evidence = dict(status="passed", minecraft="26.3", loader="fabric", scenarios={"companions":phase})
        with self.assertRaises(KeyError):
            checks.validate(row, evidence)
        evidence["scenarios"]["shared-wheels"] = phase
        self.assertEqual(len(checks.validate(row, evidence)["providers"]), 4)
        checks.save(dict(row, status="PASS", evidence=__file__, sha256=checks.digest(Path(__file__))), self.contracts)
        with wb.database(readonly=True) as con:
            history = {r["check"]:r for r in wb.rows(con, "ecosystem")}
        self.assertEqual(set(history["shared-wheels"]["revisions"]), {"hammer","builders-workshop"})
        self.assertEqual(len(history["companions"]["revisions"]), 4)
        self.specs["hammer"]["dirty"] = "changes"
        self.assertEqual(checks.integrations(mod="hammer")["items"][0]["status"], "BLOCKED")

    def test_renderer_is_client_only_and_requires_loaded_version(self):
        folder = Path(self.specs["frenchies"]["checkout"])
        path = folder / "gradle/providers.json"
        data = json.loads(path.read_bytes())
        data["providers"]["sodium"] = dict(clientOnly=True)
        data["versions"]["26.3"]["sodium"] = dict(fabric=["maven.modrinth:AANobbMI:WpLMZKBh"])
        path.write_text(json.dumps(data))
        self.assertNotIn("sodium", checks.providers(folder, "26.3-fabric")[0])
        row = checks.integrations(suite="mining-light-sodium", target="26.3-fabric")["items"][0]
        self.assertEqual(list(row["pins"]), ["sodium"])
        args = checks.command(row, {"frenchies": folder}, folder / "result.json", True)
        self.assertEqual(args[-3:], ["-Renderer", "sodium", "-Offline"])
        result = dict(status="passed", target=row["target"], providers={}, tests=["mininglight"], native=True)
        with self.assertRaises(ValueError):
            checks.validate(row, result)
        checks.validate(row, dict(result, providers={"sodium":"0.9.4"}))

    def test_native_light(self):
        row = checks.integrations(suite="mining-light", target="26.3-fabric")["items"][0]
        result = dict(status="passed", target=row["target"], providers={}, tests=["mininglight"])
        with self.assertRaises(ValueError):
            checks.validate(row, result)
        checks.validate(row, dict(result, native=True))

import csv
import json
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import workbench_packs as packs


class PackTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "modpack-memory.json"
        self.policy = json.loads(packs.CONFIG.read_text(encoding="utf-8"))
        self.profile = next(p for p in self.policy["profiles"] if p["pack"] == "All the Mods 11 1.0.0")
        self.manifest = dict(minecraft=dict(version="26.1.2", recommendedRam=6144,
                                            modLoaders=[dict(id="neoforge-26.1.2.130")]))
        self.profile["manifestSha256"] = packs.fingerprint(self.manifest)
        self.config.write_text(json.dumps(self.policy))

    def test_new_release_keeps_older_manifest_selectable(self):
        newer = dict(self.manifest, version="1.0.1")
        profile = dict(self.profile, pack="All the Mods 11 1.0.1",
                       manifestSha256=packs.fingerprint(newer))
        self.policy["profiles"].insert(0, profile)
        self.config.write_text(json.dumps(self.policy))
        self.assertEqual(packs.plan(newer, "pair", self.config)["pack"], profile["pack"])
        self.assertEqual(packs.plan(self.manifest, "pair", self.config)["pack"], self.profile["pack"])
        with self.assertRaises(ValueError):
            packs.plan(dict(newer, version="unknown"), "pair", self.config)

    def test_profiles_and_pair(self):
        rows = self.policy["profiles"]
        self.assertEqual(len(rows), len({r["manifestSha256"] for r in rows}))
        for row in rows:
            manifest = dict(minecraft=dict(version=row["minecraft"], recommendedRam=row["manifestMiB"],
                                           modLoaders=[dict(id=row["loader"])]))
            copy = dict(row, manifestSha256=packs.fingerprint(manifest))
            config = self.root / "one.json"
            config.write_text(json.dumps(dict(self.policy, profiles=[copy])))
            for mode in ("client", "server", "pair"):
                plan = packs.plan(manifest, mode, config)
                self.assertEqual(plan["java"], 21 if row["minecraft"] == "1.21.1" else 25)
            self.assertRegex(row["manifestSha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(row["sources"] and row["basis"] and row["reviewed"])
            self.assertGreaterEqual(row["clientGiB"] * 1024, row["manifestMiB"] or 0)
        for mode, size in [("pair", 26), ("client", 14), ("server", 12)]:
            self.assertEqual(packs.plan(self.manifest, mode, self.config)["reserveGiB"], size)
        with self.assertRaisesRegex(ValueError, "Review official"):
            packs.plan(dict(self.manifest, version="changed"), "pair", self.config)
        self.profile["clientGiB"] = 5
        self.config.write_text(json.dumps(self.policy))
        with self.assertRaisesRegex(ValueError, "undersized"):
            packs.plan(self.manifest, "client", self.config)

    @unittest.skipUnless(shutil.which("java"), "JDK required")
    def test_actual_hotspot_heaps(self):
        args = ["java", "-Xms16m", "-Xmx128m", "-XX:+PrintFlagsFinal", "-version"]
        with self.assertRaises(RuntimeError):
            packs.pack_java("unreserved", args)
        with patch.dict(os.environ, WORKBENCH_PACK_PLAN=json.dumps(packs.plan(self.manifest, "pair", self.config))):
            for role, size in [("client", 10), ("server", 8)]:
                with packs.pack_java(role, args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as java:
                    output = java.communicate(timeout=15)[0]
                self.assertEqual(java.returncode, 0, output)
                self.assertRegex(output, rf"\bMaxHeapSize\s+=\s+{size * 2**30}\b")


@unittest.skipUnless(shutil.which("pwsh") and os.name == "nt", "Windows PowerShell 7 required")
class AdmissionTest(unittest.TestCase):
    def setUp(self):
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve(strict=True)
        for path in ["Invoke-MinecraftCheck.ps1", "tools/WorkbenchMemory.ps1"]:
            (self.root / path).parent.mkdir(exist_ok=True)
            shutil.copyfile(WORKSPACE / path, self.root / path)
        for relative in ("tools/workbench_packs.py", "tools/workbench_java.py", "worlds/field-day.json"):
            (self.root / relative).parent.mkdir(exist_ok=True)
            shutil.copyfile(WORKSPACE / relative, self.root / relative)
        # This fixture runs a PowerShell wait loop only. The real agent is
        # exercised by the direct JVM tests.
        guard = self.root / "tools/playtest/mouse/build_guard.py"
        guard.parent.mkdir(parents=True)
        guard.write_text("import sys; sys.exit(0)")
        policy = json.loads(packs.CONFIG.read_text(encoding="utf-8"))
        profile = policy["profiles"][0]
        manifest = dict(minecraft=dict(version=profile["minecraft"], recommendedRam=profile["manifestMiB"],
                                       modLoaders=[dict(id=profile["loader"])]))
        profile["manifestSha256"] = packs.fingerprint(manifest)
        (self.root / "modpack-memory.json").write_text(json.dumps(policy))
        (self.root / "manifest.json").write_text(json.dumps(manifest))
        # Control only the Windows sample in a disposable launcher copy.
        with (self.root / "tools/WorkbenchMemory.ps1").open("a") as script:
            script.write("""
function Get-WorkbenchMemory {
    $ram,$commit = (Get-Content "$PSScriptRoot/../available").Split(',')
    @{TotalPhysical=64GB; CommitLimit=100GB; FreePhysical=([long]$ram*1GB); FreeCommit=([long]$commit*1GB)}
}
""")
        (self.root / "test.ps1").write_text("""
param($Name, $Mode, $Kind)
$ErrorActionPreference = 'Stop'
$memory = @{}
if ($Mode -eq 'server') { $memory = @{ Modpack = 'manifest.json'; PackMode = 'server'; ThirdPartyPackRequested = $true } }
./Invoke-MinecraftCheck.ps1 -Kind $Kind -IsolatedRun:($Kind -ne 'Build') -Checkout . @memory -Run {
    Set-Content "$Name.started" $workbenchLockMilliseconds
    while (!(Test-Path "$Name.done")) { Start-Sleep -Milliseconds 50 }
    if ($Name -eq 'failure') { throw 'intentional' }
}
""")

    def available(self, ram, commit):
        temp = self.root / "sample"
        temp.write_text(f"{ram},{commit}")
        temp.replace(self.root / "available")

    def launch(self, name, kind="Headless", *, pack=False):
        with (self.root / name).open("w") as log:
            proc = subprocess.Popen(["pwsh", "-NoProfile", "-File", "test.ps1", name, "server" if pack else "ordinary", kind],
                                    cwd=self.root, stdout=log, stderr=subprocess.STDOUT, env=self.env)
        def cleanup():
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        self.addCleanup(cleanup)
        return proc

    def wait_for(self, name, message=None):
        for _ in range(150):
            if message and message in (self.root / name).read_text(errors="replace"):
                return
            if not message and (self.root / (name + ".started")).exists():
                return
            time.sleep(.08)
        self.fail((self.root / name).read_text(errors="replace"))

    def test_portable_lab_reservation_is_linked_once_and_expires_after_crash(self):
        self.available(16, 16)
        lab = self.root / "portable"
        shutil.copytree(self.root, lab, ignore=shutil.ignore_patterns("portable"))
        locks = self.root / ".locks"
        locks.mkdir()
        # Share only the lock directory, keeping launcher traces under separate roots.
        launcher = lab / "Invoke-MinecraftCheck.ps1"
        launcher.write_text(launcher.read_text().replace("Join-Path $PSScriptRoot '.locks'",
                                                        "Join-Path $PSScriptRoot '../.locks'"))
        from unittest.mock import patch
        with patch.object(self, "root", lab):
            pack = self.launch("holder", pack=True)
            self.wait_for("holder")
        for name in ("live", "stale", "released"):
            (self.root / (name + ".done")).touch()
            if name == "live":
                self.available(11, 12)
            worker = self.launch(name)
            if name == "live":
                self.wait_for(name, "12 GiB reserved")
                self.available(16, 16)
            self.assertEqual(worker.wait(timeout=12), 0)
            # Traces are unordered, and the file can remain on disk after a crash.
            if name == "live":
                owner = next(locks.glob("memory-*.lease.owner"))
                record = json.loads(owner.read_text())
                self.assertEqual(pack.pid, record["pid"])
                self.assertEqual("server", record["packMode"])
                self.assertTrue(Path(record["trace"]).is_relative_to(lab))
                admitted = next(e for e in self.traces()[0] if e["event"] == "admitted")
                wait = next(e for e in self.traces()[0] if e["event"] == "waiting")
                self.assertEqual(record, wait["owner"])
                self.assertEqual([record], wait["reservations"])
                self.assertEqual([record], admitted["reservations"])
                self.assertEqual(12, admitted["reservedGiB"])
                self.assertEqual(record, json.loads(Path(record["trace"]).read_text().splitlines()[-1])["reservation"])
                owner.write_text(json.dumps(dict(record, processStartUtcTicks="0")))
            elif name == "stale":
                pack.kill()
                pack.wait(timeout=5)
        rows = [e for events in self.traces() for e in events if e["event"] == "admitted"]
        self.assertCountEqual([12, 12, 0], [e["reservedGiB"] for e in rows])
        self.assertEqual(1, sum("pid" in r for e in rows for r in e["reservations"]))

    def test_only_live_pack_reservations_count_after_crash_and_failure(self):
        self.available(12, 12)
        first = self.launch("first", pack=True)
        self.wait_for("first")
        self.available(11, 12)
        ordinary = self.launch("ordinary")
        self.wait_for("ordinary", "12 GiB reserved")
        first.kill()
        first.wait(timeout=5)
        self.wait_for("ordinary")
        self.available(12, 12)
        (self.root / "failure.done").touch()
        failed = self.launch("failure", pack=True)
        self.wait_for("failure")
        self.assertNotEqual(failed.wait(timeout=5), 0)
        self.available(0, 0)
        (self.root / "final.done").touch()
        final = self.launch("final")
        self.assertEqual(final.wait(timeout=10), 0)
        (self.root / "ordinary.done").touch()
        self.assertEqual(ordinary.wait(timeout=5), 0)
        traces = self.traces()
        self.assertCountEqual(["admitted", "returned", "error", "returned"], [t[-1]["event"] for t in traces])
        error = next(t[-1] for t in traces if t[-1]["event"] == "error")
        self.assertEqual(12, error["requestedGiB"])

    def traces(self):
        return [[json.loads(line) for line in f.read_text().splitlines()]
                for f in (self.root / ".workbench/memory").glob("*.jsonl")]

    def test_checkout_wait_is_separate_from_memory(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, env=self.env)
        self.available(64, 80)
        first = self.launch("first", kind="Build")
        self.wait_for("first")
        other = self.launch("other", kind="Build")
        self.wait_for("other", "Waiting for Workbench shared resource")
        (self.root / "first.done").touch()
        self.assertEqual(first.wait(timeout=5), 0)
        self.wait_for("other")
        (self.root / "other.done").touch()
        self.assertEqual(other.wait(timeout=5), 0)
        waiting = next(t for t in self.traces() if t[0]["event"] == "waiting")
        self.assertEqual("shared resource", waiting[0]["reason"])
        self.assertEqual(first.pid, waiting[0]["owner"]["pid"])
        self.assertEqual("Build", waiting[0]["owner"]["kind"])
        self.assertTrue(waiting[0]["resource"])
        self.assertEqual([], list((self.root / ".locks").glob("*.owner")))
        self.assertGreaterEqual(waiting[-1]["resourceWaitMs"], 400)
        self.assertEqual(0, waiting[-1]["memoryWaitMs"])

    def test_spacing_during_pressure_does_not_hold_other_resources(self):
        self.available(64, 80)
        first = self.launch("first", kind="ScriptedClient")
        self.wait_for("first")
        self.available(40, 6)
        other = self.launch("other", kind="ScriptedClient")
        self.wait_for("other", "JVM startup spacing")
        self.wait_for("other")
        self.assertIsNone(first.poll())
        for name, proc in [("first", first), ("other", other)]:
            (self.root / (name + ".done")).touch()
            self.assertEqual(proc.wait(timeout=5), 0)
        trace = next(t for t in self.traces() if t[0]["pid"] == other.pid)
        self.assertEqual(trace[0]["owner"]["pid"], first.pid)
        self.assertGreater(trace[-1]["startupWaitMs"], 0)
        self.assertEqual(trace[-1]["memoryWaitMs"], 0)

    def test_ordinary_checks_only_log_memory_even_at_zero(self):
        self.available(0, 0)
        guard = self.root / "tools/playtest/mouse/build_guard.py"
        guard.write_text('import sys\nassert sys.argv[1:] == ["--check"]\n')
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
$ErrorActionPreference = 'Stop'
. ./tools/WorkbenchMemory.ps1
Initialize-WorkbenchMemory
./Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout . -IsolatedRun -Run {
    Start-Sleep -Milliseconds 2250
    if (!(Test-Path ([IO.Path]::ChangeExtension($memoryTrace.Path, 'csv')))) { throw 'no live samples' }
}
./Invoke-MinecraftCheck.ps1 -Kind Build -Checkout . -IsolatedRun -Run {}
./Invoke-MinecraftCheck.ps1 -Kind ScriptedClient -Checkout . -IsolatedRun -Run {
    if ($env:MINECRAFT_PLAYTEST_INPUT -ne 'hidden') { throw 'missing hidden guard' }
}
./Invoke-MinecraftCheck.ps1 -Kind Client -Checkout . -IsolatedRun -Run {
    if ($env:MINECRAFT_PLAYTEST_INPUT -ne 'visible') { throw 'missing visible guard' }
}
"""], cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        traces = {trace[0]["kind"]: trace for trace in self.traces()}
        self.assertEqual({"Build", "Headless", "ScriptedClient", "Client"}, traces.keys())
        for start, end in traces.values():
            self.assertEqual(("admitted", "returned"), (start["event"], end["event"]))
            self.assertEqual((0, 0), (start["freeRamGiB"], start["freeCommitGiB"]))
            self.assertEqual(0, end["memoryWaitMs"])
            self.assertEqual((0, 0), (start["requestedGiB"], start["reservedGiB"]))
            self.assertEqual(start["id"], end["id"])
        end = traces["Headless"][-1]
        self.assertGreaterEqual(end["samples"], 2)
        path = self.root / ".workbench/memory" / (end["id"] + ".csv")
        with path.open() as f:
            samples = list(csv.DictReader(f))
        self.assertEqual(end["samples"], len(samples))
        self.assertEqual(end["recordedSamples"], len(samples))
        self.assertLess(datetime.fromisoformat(samples[0]["utc"]), datetime.fromisoformat(samples[-1]["utc"]))
        for free, total, minimum in [("freeRamBytes", "totalRamBytes", "minFreeRamGiB"),
                                     ("freeCommitBytes", "commitLimitBytes", "minFreeCommitGiB")]:
            self.assertTrue(all(0 <= int(row[free]) <= int(row[total]) for row in samples))
            self.assertAlmostEqual(min(int(row[free]) for row in samples) / 2**30, end[minimum], places=3)
        self.assertGreaterEqual(end["runMs"], 2000)
        self.assertGreaterEqual(end["minFreeRamGiB"], 0)
        self.assertGreaterEqual(end["minFreeCommitGiB"], 0)
        self.assertEqual([], list((self.root / ".locks").glob("memory-*.lease")))

    def test_no_lease_waits_for_active_reservation_and_records_run_failure(self):
        self.available(12, 12)
        holder = self.launch("holder", pack=True)
        self.wait_for("holder")
        self.available(12, 11)
        failure = self.launch("failure")
        self.wait_for("failure", "0 GiB requested, 12 GiB reserved")
        self.assertFalse((self.root / "failure.started").exists())
        self.available(12, 12)
        self.wait_for("failure")
        self.assertIsNone(holder.poll())
        (self.root / "holder.done").touch()
        self.assertEqual(holder.wait(timeout=5), 0)
        (self.root / "failure.done").touch()
        self.assertNotEqual(failure.wait(timeout=5), 0)
        waiting, admitted, error = next(t for t in self.traces() if t[-1]["event"] == "error")
        self.assertEqual("memory", waiting["reason"])
        self.assertEqual("admitted", admitted["event"])
        self.assertEqual([0, 0, 0], [e["requestedGiB"] for e in (waiting, admitted, error)])
        self.assertEqual((12, 12), (waiting["reservedGiB"], admitted["reservedGiB"]))
        self.assertEqual([], list((self.root / ".locks").glob("memory-0-*.lease")))

    def test_unavailable_sample_only_blocks_pack_admission(self):
        with (self.root / "tools/WorkbenchMemory.ps1").open("a") as script:
            script.write("function Get-WorkbenchMemory { throw 'sample unavailable' }\n")
        (self.root / "ordinary.done").touch()
        self.assertEqual(self.launch("ordinary").wait(timeout=10), 0)
        check = self.launch("pack", pack=True)
        self.assertNotEqual(check.wait(timeout=10), 0)
        self.assertIn("sample unavailable", (self.root / "pack").read_text())
        self.assertFalse((self.root / "pack.started").exists())
        start, end = self.traces()[0]
        self.assertNotIn("freeRamGiB", start)
        self.assertEqual("returned", end["event"])

    def test_sample_write_error_keeps_in_memory_statistics(self):
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
$ErrorActionPreference = 'Stop'
. ./tools/WorkbenchMemory.ps1
Initialize-WorkbenchMemory
$probe = [Workbench.MemoryProbe]::new($PWD.Path)
$probe.Dispose()
if (!$probe.Samples -or $probe.Recorded) { throw 'sample failure broke summary' }
"""], cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_logging_failure_does_not_block_a_check(self):
        (self.root / ".workbench").write_text("not a directory")
        self.available(64, 80)
        (self.root / "safe.done").touch()
        check = self.launch("safe")
        self.assertEqual(check.wait(timeout=10), 0)
        self.assertTrue((self.root / "safe.started").exists())

    def test_pressure_then_recovery(self):
        for name, ram, commit in [("physical", 11, 80), ("commit", 55, 11)]:
            self.available(ram, commit)
            proc = self.launch(name, pack=True)
            self.wait_for(name, "12 GiB requested")
            self.assertFalse((self.root / (name + ".started")).exists())
            self.available(12, 12)
            self.wait_for(name)
            (self.root / (name + ".done")).touch()
            self.assertEqual(proc.wait(timeout=5), 0)
            self.assertGreater(int((self.root / (name + ".started")).read_text()), 1000)

    def test_pack_without_explicit_request_stops_before_reservation(self):
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
./Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout . -Modpack manifest.json -PackMode server -Run { throw 'unsafe' }
"""], cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("explicit request", result.stderr)
        self.assertFalse(list(self.traces()))

    def test_pack_launch_uses_plan_and_restores_environment(self):
        self.available(12, 12)
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
$ErrorActionPreference = 'Stop'
$env:_JAVA_OPTIONS = '-Xmx1G'
./Invoke-MinecraftCheck.ps1 -Kind Headless -IsolatedRun -Checkout . -ThirdPartyPackRequested -Modpack manifest.json -PackMode server -Run {
    if ($env:_JAVA_OPTIONS -ne '-Xmx1G -Xmx8G' -or $requestGiB -ne 12) { throw 'wrong server budget' }
}
if ($env:_JAVA_OPTIONS -ne '-Xmx1G') { throw 'leaked heap' }
try {
    ./Invoke-MinecraftCheck.ps1 -Kind ScriptedClient -IsolatedRun -Checkout . -ThirdPartyPackRequested -Modpack manifest.json -PackMode pair -MemoryWaitSeconds 1 -Run { throw 'unsafe' }
    throw 'unexpected success'
} catch {
    if ($_.Exception.Message -notlike '*memory wait expired*26 GiB requested*') { throw }
    Write-Output 'Pair deferred before launch'
}
"""], cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Pair deferred before launch", result.stdout)
        pair = next(t for t in self.traces() if t[0]["packMode"] == "pair")
        self.assertEqual(["waiting", "timeout"], [e["event"] for e in pair])
        self.assertEqual(26, pair[-1]["requestedGiB"])
        self.assertEqual(json.loads(packs.CONFIG.read_text())["profiles"][0]["pack"], pair[0]["pack"])
        self.assertGreaterEqual(pair[-1]["memoryWaitMs"], 1000)

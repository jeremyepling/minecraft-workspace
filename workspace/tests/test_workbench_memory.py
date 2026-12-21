import json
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

    def test_profiles_and_pair(self):
        rows = self.policy["profiles"]
        self.assertEqual(len(rows), len({r["manifestSha256"] for r in rows}))
        for row in rows:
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
        self.root = Path(tmp.name)
        for path in ["Invoke-MinecraftCheck.ps1", "tools/WorkbenchMemory.ps1", "ecosystem.json"]:
            (self.root / path).parent.mkdir(exist_ok=True)
            shutil.copyfile(WORKSPACE / path, self.root / path)
        # Control only the Windows sample in a disposable launcher copy.
        with (self.root / "tools/WorkbenchMemory.ps1").open("a") as script:
            script.write("""
function Get-WorkbenchMemory {
    $ram,$commit = (Get-Content "$PSScriptRoot/../available").Split(',')
    @{TotalPhysical=64GB; CommitLimit=100GB; FreePhysical=([long]$ram*1GB); FreeCommit=([long]$commit*1GB)}
}
""")
        (self.root / "test.ps1").write_text("""
param($Name, [int]$Amount, $Kind)
$ErrorActionPreference = 'Stop'
$memory = @{}
if ($Amount) { $memory.MemoryGiB = $Amount }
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

    def launch(self, name, amount=0, kind="Headless"):
        with (self.root / name).open("w") as log:
            proc = subprocess.Popen(["pwsh", "-NoProfile", "-File", "test.ps1", name, str(amount), kind],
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

    def test_concurrent_direct_and_isolated_checks_release_on_crash_and_failure(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, env=self.env)
        self.available(10, 14)
        first = self.launch("first", 3, kind="Build")
        self.wait_for("first")
        second = self.launch("second", 3)
        self.wait_for("second")
        third = self.launch("failure", 3)
        self.wait_for("failure", "6 GiB reserved")
        self.assertFalse((self.root / "failure.started").exists())
        first.kill()
        first.wait(timeout=5)
        self.wait_for("failure")
        (self.root / "failure.done").touch()
        self.assertNotEqual(third.wait(timeout=5), 0)
        final = self.launch("final", 3)
        self.wait_for("final")
        self.assertIsNone(second.poll())
        for name, proc in [("final", final), ("second", second)]:
            (self.root / (name + ".done")).touch()
            self.assertEqual(proc.wait(timeout=5), 0)

        traces = self.traces()
        self.assertEqual(4, len(traces))
        self.assertCountEqual(["admitted", "returned", "error", "returned"], [t[-1]["event"] for t in traces])
        failed = next(t for t in traces if t[-1]["event"] == "error")
        self.assertGreaterEqual(failed[-1]["memoryWaitMs"], 1500)
        self.assertEqual(3, failed[-1]["requestedGiB"])
        self.assertEqual(3, failed[-2]["reservedGiB"])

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
        self.assertGreaterEqual(waiting[-1]["resourceWaitMs"], 400)
        self.assertEqual(0, waiting[-1]["memoryWaitMs"])

    def test_ordinary_checks_keep_margins_and_telemetry_without_leases(self):
        policy = json.loads((self.root / "ecosystem.json").read_text())["checkMemoryGiB"]
        self.assertEqual(dict(keepPhysical=4, keepCommit=8), policy)
        self.available(4, 8)
        guard = self.root / "tools/playtest/mouse/build_guard.py"
        guard.parent.mkdir(parents=True)
        guard.write_text('import sys\nassert sys.argv[1:] == ["--check"]\n')
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
$ErrorActionPreference = 'Stop'
. ./tools/WorkbenchMemory.ps1
Initialize-WorkbenchMemory
./Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout . -IsolatedRun -Run {
    Start-Sleep -Milliseconds 2250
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
            self.assertEqual((4, 8), (start["freeRamGiB"], start["freeCommitGiB"]))
            self.assertEqual((0, 0), (start["requestedGiB"], start["reservedGiB"]))
            self.assertEqual(start["id"], end["id"])
        end = traces["Headless"][-1]
        self.assertGreaterEqual(end["samples"], 2)
        self.assertGreaterEqual(end["runMs"], 2000)
        self.assertGreaterEqual(end["minFreeRamGiB"], 0)
        self.assertGreaterEqual(end["minFreeCommitGiB"], 0)
        self.assertEqual([], list((self.root / ".locks").glob("memory-*.lease")))

    def test_no_lease_waits_for_active_reservation_and_records_run_failure(self):
        self.available(8, 12)
        holder = self.launch("holder", 4)
        self.wait_for("holder")
        self.available(8, 11)
        failure = self.launch("failure")
        self.wait_for("failure", "0 GiB requested, 4 GiB reserved")
        self.assertFalse((self.root / "failure.started").exists())
        (self.root / "holder.done").touch()
        self.assertEqual(holder.wait(timeout=5), 0)
        self.wait_for("failure")
        (self.root / "failure.done").touch()
        self.assertNotEqual(failure.wait(timeout=5), 0)
        waiting, admitted, error = next(t for t in self.traces() if t[-1]["event"] == "error")
        self.assertEqual("memory", waiting["reason"])
        self.assertEqual("admitted", admitted["event"])
        self.assertEqual([0, 0, 0], [e["requestedGiB"] for e in (waiting, admitted, error)])
        self.assertEqual((4, 0), (waiting["reservedGiB"], admitted["reservedGiB"]))
        self.assertEqual([], list((self.root / ".locks").glob("memory-0-*.lease")))

    def test_invalid_explicit_requests_and_memory_measurement_errors_block_launch(self):
        self.available(4, 8)
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
$ErrorActionPreference = 'Stop'
foreach ($amount in 0, -1) {
    try {
        ./Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout . -IsolatedRun -MemoryGiB $amount -Run { throw 'unsafe' }
        throw 'unexpected success'
    } catch {
        if ($_.Exception.GetType().Name -ne 'ParameterBindingValidationException') { throw }
    }
}
Add-Content ./tools/WorkbenchMemory.ps1 "`nfunction Get-WorkbenchMemory { throw 'sample unavailable' }"
try {
    ./Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout . -IsolatedRun -Run { throw 'unsafe' }
    throw 'unexpected success'
} catch {
    if ($_.Exception.Message -ne 'sample unavailable') { throw }
}
Write-Output 'Invalid requests and unavailable samples deferred'
"""], cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Invalid requests and unavailable samples deferred", result.stdout)
        self.assertEqual([], self.traces())
        self.assertEqual([], list((self.root / ".locks").glob("memory-*.lease")))

    def test_logging_failure_does_not_block_a_check(self):
        (self.root / ".workbench").write_text("not a directory")
        self.available(64, 80)
        (self.root / "safe.done").touch()
        check = self.launch("safe")
        self.assertEqual(check.wait(timeout=10), 0)
        self.assertTrue((self.root / "safe.started").exists())

    def test_pressure_then_recovery(self):
        for name, ram, commit in [("physical", 15, 80), ("commit", 55, 19)]:
            self.available(ram, commit)
            proc = self.launch(name, 12)
            self.wait_for(name, "12 GiB requested")
            self.assertFalse((self.root / (name + ".started")).exists())
            self.available(16, 20)
            self.wait_for(name)
            (self.root / (name + ".done")).touch()
            self.assertEqual(proc.wait(timeout=5), 0)
            self.assertGreater(int((self.root / (name + ".started")).read_text()), 1000)

    def test_pack_launch_uses_plan_and_restores_environment(self):
        shutil.copyfile(packs.__file__, self.root / "tools/workbench_packs.py")
        policy = json.loads(packs.CONFIG.read_text(encoding="utf-8"))
        profile = policy["profiles"][0]
        manifest = dict(minecraft=dict(version=profile["minecraft"], recommendedRam=profile["manifestMiB"],
                                       modLoaders=[dict(id=profile["loader"])]))
        profile["manifestSha256"] = packs.fingerprint(manifest)
        (self.root / "modpack-memory.json").write_text(json.dumps(policy))
        (self.root / "manifest.json").write_text(json.dumps(manifest))
        self.available(16, 20)
        result = subprocess.run(["pwsh", "-NoProfile", "-Command", """
$ErrorActionPreference = 'Stop'
$env:_JAVA_OPTIONS = '-Xmx1G'
./Invoke-MinecraftCheck.ps1 -Kind Headless -IsolatedRun -Checkout . -Modpack manifest.json -PackMode server -MemoryGiB 1 -Run {
    if ($env:_JAVA_OPTIONS -ne '-Xmx1G -Xmx8G' -or $requestGiB -ne 12) { throw 'wrong server budget' }
}
if ($env:_JAVA_OPTIONS -ne '-Xmx1G') { throw 'leaked heap' }
try {
    ./Invoke-MinecraftCheck.ps1 -Kind ScriptedClient -IsolatedRun -Checkout . -Modpack manifest.json -PackMode pair -MemoryWaitSeconds 1 -Run { throw 'unsafe' }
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
        self.assertGreaterEqual(pair[-1]["memoryWaitMs"], 1000)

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
./Invoke-MinecraftCheck.ps1 -Kind $Kind -IsolatedRun:($Kind -ne 'Build') -Checkout . -MemoryGiB $Amount -Run {
    Set-Content "$Name.started" $workbenchLockMilliseconds
    while (!(Test-Path "$Name.done")) { Start-Sleep -Milliseconds 50 }
    if ($Name -eq 'failure') { throw 'intentional' }
}
""")

    def available(self, ram, commit):
        temp = self.root / "sample"
        temp.write_text(f"{ram},{commit}")
        temp.replace(self.root / "available")

    def launch(self, name, amount=1, kind="Headless"):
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
        self.available(36, 24)
        first = self.launch("first", kind="Build")
        self.wait_for("first")
        second = self.launch("second")
        self.wait_for("second")
        third = self.launch("failure")
        self.wait_for("failure", "16 GiB reserved")
        self.assertFalse((self.root / "failure.started").exists())
        first.kill()
        first.wait(timeout=5)
        self.wait_for("failure")
        (self.root / "failure.done").touch()
        self.assertNotEqual(third.wait(timeout=5), 0)
        final = self.launch("final")
        self.wait_for("final")
        self.assertIsNone(second.poll())
        for name, proc in [("final", final), ("second", second)]:
            (self.root / (name + ".done")).touch()
            self.assertEqual(proc.wait(timeout=5), 0)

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
./Invoke-MinecraftCheck.ps1 -Kind Headless -IsolatedRun -Checkout . -Modpack manifest.json -PackMode server -Run {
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

"""Runtime selection, admission and unsupported selector regressions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import workbench_java as java
import workbench_packs as packs
import workbench_survival as survival


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def fake(self, version):
        home = self.root / f"java {version}"
        (home / "bin").mkdir(parents=True)
        (home / "release").write_text(f'JAVA_VERSION="{version}.0.1"\n')
        for name in ("java", "javac"):
            (home / "bin" / (name + java.EXE)).touch()
        return home

    def test_mixed_gradle_and_direct(self):
        legacy, modern = self.fake(21), self.fake(25)
        with patch.object(java, "candidates", return_value=[legacy, modern]):
            plan = java.resolve(["1.21.1-fabric", "26.1.2-neoforge", "26.3", "26.4.1"])
            self.assertEqual(plan["home"], str(modern.resolve()))
            self.assertEqual(list(plan["targets"].values()), [21, 25, 25, 25])
            self.assertEqual(java.resolve(["1.21.1"], True)["home"], str(legacy.resolve()))
            with self.assertRaisesRegex(ValueError, "No reviewed"):
                java.resolve(["26.99"])
            (modern / "bin" / ("javac" + java.EXE)).unlink()
            with self.assertRaisesRegex(ValueError, "JDK 25"):
                java.resolve(["1.21.1-fabric"])

    @patch("workbench_packs.subprocess.Popen")
    def test_pair_blocks_wrong_java(self, popen):
        plan = dict(minecraft="1.21.1", java=21, heapsGiB=dict(server=8, client=10))
        wrong = self.fake(25) / "bin" / ("java" + java.EXE)
        with patch.dict(os.environ, WORKBENCH_PACK_PLAN=json.dumps(plan)):
            with self.assertRaisesRegex(ValueError, "JDK 21"):
                packs.pack_java("server", [str(wrong), "-version"])
            popen.assert_not_called()

    def test_selector_must_be_registered(self):
        (self.root / "gradle").mkdir()
        name = "block_and_brush:survival_mallet_edit"
        data = dict(cases=dict(common=["block_and_brush:survival_chisel"], extended=[name]),
                    targets={"26.3-fabric": "common", "26.3-neoforge": "extended"})
        (self.root / "gradle/survival.json").write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            survival.inventory(self.root, ["26.3-fabric"], name)
        self.assertEqual(survival.inventory(self.root, ["26.3-neoforge"], name)["26.3-neoforge"], [name])

    @unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "Windows launcher")
    def test_direct_agent_rejects_an_absolute_wrong_java(self):
        # The installer builds the agent in the workspace. CI without a local
        # installation still runs the resolver and command validation above.
        if not (ROOT / ".tools/mouse/mouse.jar").is_file():
            self.skipTest("Install the local JVM guard first")
        proc = subprocess.run(["pwsh", "-NoProfile", "-Command", r"""
$ErrorActionPreference = 'Stop'
./Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout . -IsolatedRun -MinecraftVersion 1.21.1 -Run {
    $PSNativeCommandUseErrorActionPreference = $false
    & java -version
    if ($LASTEXITCODE) { throw 'Java 21 rejected' }
    & $env:WRONG_JAVA -version
    if ($LASTEXITCODE -ne 2) { throw 'Expected Java mismatch exit' }
}
exit 0
"""], cwd=ROOT, capture_output=True, text=True,
                              env=dict(os.environ, WRONG_JAVA=java.executable("26.3")))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Workbench expected Java 21, got 25", proc.stderr)

    @unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "Windows launcher")
    def test_gradle_releases_windows_worktrees(self):
        main = self.root / "main"
        (main / ".git").mkdir(parents=True)
        linked = self.root / "linked worktree"
        linked.mkdir()
        # Keep the cache path long and exercise a short checkout alias when
        # the volume supports 8.3 names, even if TEMP uses the long spelling.
        import ctypes
        alias = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(linked), alias, len(alias))
        self.assertTrue(0 < size < len(alias))
        self.assertTrue(linked.samefile(alias.value))
        (linked / ".git").write_text(f"gitdir: {main.as_posix()}/.git/worktrees/test\n")
        proc = subprocess.run(["pwsh", "-NoProfile", "-Command", r"""
$ErrorActionPreference = 'Stop'
$env:GRADLE_OPTS = '-Dkeep=yes'
function Test-GradleScope([string[]]$Paths, $HomePath, $Linked, $Private) {
    $env:GRADLE_USER_HOME = $HomePath
    try {
        ./Invoke-MinecraftCheck.ps1 -Kind Build -Checkout $Paths -IsolatedRun -Run {
            if ($env:GRADLE_OPTS -notmatch '-Dkeep=yes') { throw 'lost options' }
            if ($env:GRADLE_OPTS.Contains('-Dorg.gradle.vfs.watch=false') -ne $Linked) { throw 'wrong watch policy' }
            if ($env:GRADLE_OPTS.Contains('-Dorg.gradle.daemon=false') -ne $Private) { throw 'wrong daemon policy' }
            throw 'intentional'
        }
    } catch { if ($_.Exception.Message -ne 'intentional') { throw } }
    if ($env:GRADLE_OPTS -ne '-Dkeep=yes') { throw 'options leaked' }
}
Test-GradleScope $env:PRIMARY $env:CACHE $false $false
Test-GradleScope $env:LINKED "$env:LINKED-cache" $true $false
Test-GradleScope $env:LINKED 'local/gradle-home' $true $true
Test-GradleScope @($env:PRIMARY, $env:LINKED) $env:CACHE $true $true
exit 0
"""], cwd=ROOT, capture_output=True, text=True,
                              env=dict(os.environ, PRIMARY=str(main), LINKED=alias.value,
                                       CACHE=str(linked.resolve(strict=True) / "cache")))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    @unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "Windows launcher")
    def test_scoped_gradle_environment(self):
        proc = subprocess.run(["pwsh", "-NoProfile", "-Command", r"""
$ErrorActionPreference = 'Stop'
$env:JAVA_HOME = 'deliberately invalid'
$original = $env:PATH
$opts = $env:GRADLE_OPTS
try {
    ./Invoke-MinecraftCheck.ps1 -Kind Build -Checkout . -IsolatedRun -GradleTarget 1.21.1-fabric,26.3-neoforge -Run {
        if ($javaPlan.launch -ne 25 -or $javaPlan.targets.'1.21.1-fabric' -ne 21) { throw 'wrong plan' }
        if ((Get-Command java.exe).Path -ne (Join-Path $env:JAVA_HOME 'bin/java.exe')) { throw 'wrong path' }
        throw 'intentional'
    }
} catch { if ($_.Exception.Message -ne 'intentional') { throw } }
if ($env:JAVA_HOME -ne 'deliberately invalid' -or $env:PATH -ne $original -or
    "$env:GRADLE_OPTS" -ne "$opts") { throw 'environment changed' }
exit 0
"""], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

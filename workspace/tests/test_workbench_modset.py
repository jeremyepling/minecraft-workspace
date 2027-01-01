"""Disposable git checkouts and fake PowerShell runners. No Java, game or live profile."""
import hashlib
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
import workbench as wb
import workbench_modset as modset
import workbench_integrations as checks
import workbench_queue as queue


def write(root, rel, text):
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf8")
    return target


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7")
class Staging(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "workspace"
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.enterContext(patch.dict(os.environ, env, clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.home.mkdir()
        self.paths = {key: self.root / key / "main" for key in modset.PARAMETERS}
        self.workshop = self.paths["builders-workshop"]
        self.hammer = self.paths["hammer"]
        self.core = self.paths["florafauna"]
        for name, path in self.paths.items():
            mod_id = "block_and_brush" if name == "builders-workshop" else name
            write(path, "gradle.properties", f"mod_id={mod_id}\nmod_version=1\n")
            write(path, "versions/26.3-fabric/gradle.properties", "minecraft_version=26.3\n")
            write(path, "versions/1.21.1-neoforge/gradle.properties", "minecraft_version=1.21.1\n")

    def test_direct_script_keeps_dirty_inputs_and_archives_private_logs(self):
        write(self.core, ".gitignore", "*.log\n")
        write(self.core, "scripts/test_integrations.ps1", """
param($Workspace,$CoreDir,$HammerDir,$FrenchiesDir,$WorkshopDir,$Target,$Loader,$Scenario,$EvidencePath,[switch]$Offline)
$ErrorActionPreference = 'Stop'
if (!$Offline -or $Scenario -ne 'companions' -or !(Test-Path "$WorkshopDir/dirty")) {throw 'Missing edit or option'}
if ($CoreDir -notlike '*worktrees*' -or $HammerDir -notlike '*worktrees*' -or
        $FrenchiesDir -notlike '*worktrees*') {throw 'Unisolated inputs'}
$phase = "$CoreDir/client.log"
Set-Content $phase 'private result'
@{status='passed'; minecraft=$Target;loader=$Loader;scenarios=@{companions=@{logs=@($phase)}}} |
    ConvertTo-Json -Depth 6 | Set-Content $EvidencePath
""")
        for p in self.paths.values():
            for args in [["init","-q"], ["add","."], ["-c","user.name=Test","-c","user.email=test@example.invalid",
                                                       "commit","-qm","test"]]:
                subprocess.run(["git","-C",str(p),*args], check=True)
        write(self.workshop, "dirty", "latest")
        shutil.copyfile(ROOT / "Invoke-ModSet.ps1", self.home / "Invoke-ModSet.ps1")
        shutil.copyfile(ROOT / "ecosystem.json", self.home / "ecosystem.json")
        for name in ("workbench_modset", "workbench", "workbench_coordinator", "ecosystem", "workbench_private_checkouts",
                     "workbench_integrations", "workbench_queue"):
            write(self.home, "tools/" + name + ".py", (ROOT / "tools" / (name + ".py")).read_text(encoding="utf8"))
        subprocess.run(["pwsh", "-NoProfile", "-File", str(self.home / "Invoke-ModSet.ps1"),
                        "-Task", "testIntegrations", "-Offline", "-Scenario", "companions"], check=True)
        receipt, = wb.DATA.glob("integrations/*/archived.json")
        result = json.loads(receipt.read_text())
        self.assertEqual(set(result["stagedRevisions"]), set(self.paths) - {"builders-workshop"})
        self.assertEqual(Path(next(iter(result["logSha256"]))).read_text().strip(), "private result")
        self.assertFalse(list(self.root.glob("*/worktrees/wb-*")))
        self.assertEqual((self.workshop / "dirty").read_text(), "latest")

        # Direct GameTests keep the selected core and all dirty sources under real locks.
        write(self.home, "Invoke-MinecraftCheck.ps1", """
param($Kind,[string[]]$Checkout,$GradleTarget,$Run,[switch]$RequireMouseCapture)
if ($Kind -ne 'Headless' -or $Checkout.Count -ne 4 -or $Checkout[0] -notlike '*florafauna*main' -or
        !($options -contains '-PgameTestFilter=sample') -or !($options -contains '--offline')) {throw 'incorrect invocation'}
if (@($Checkout -like '*worktrees*').Count -ne 2) {throw 'unisolated companions'}
Set-Content "$PSScriptRoot/guard.out" $GradleTarget
""")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(self.home / "Invoke-ModSet.ps1"),
                        "-Task", "rungametestserver", "-Offline", "-GameTestFilter", "sample"], check=True)
        self.assertEqual((self.home / "guard.out").read_text().strip(), "1.21.1-neoforge")
        self.assertFalse(list(self.root.glob("*/worktrees/wb-*")))

    def test_cached_wheel_requires_latest_matching_clean_pass(self):
        row = dict(target="26.3-fabric", revisions={"builders-workshop": "abc"})
        spec = dict(mod="builders-workshop", revision="abc", kind="parity", dirty=None, targets=[row["target"]])
        sha = hashlib.sha512(b"copy").hexdigest()
        jar = dict(name="block_and_brush-26.3-fabric-1.jar", sha512=sha)
        cached = queue.artifact_path(sha)
        write(cached.parent, cached.name, "copy")
        with wb.database() as con:
            key = queue.insert(con, spec)
            queue.save(con, queue.lookup(con, key), "PASS", artifacts={row["target"]: jar})
            queue.insert(con, dict(spec, revision="other"))
        self.assertEqual(checks.wheel_artifact(row, self.workshop), ["-CachedJar", str(cached), "-CachedSha512", sha])
        with wb.database() as con:
            queue.insert(con, spec)
        self.assertEqual(checks.wheel_artifact(row, self.workshop), [])

    def test_wheel_client_reads_private_bytes_with_only_hammer_locked(self):
        write(self.home, "manual-playtests/frenchies-field-day/Base-26.3-fabric-block_and_brush+hammer.zip", "fake")
        write(self.home, "Invoke-MinecraftCheck.ps1", """
param($Kind,[string[]]$Checkout,$GradleTarget,$Run)
if ($Checkout.Count -ne 1) {throw 'expected exactly one checkout'}
if ($Kind -eq 'Build') {
    if ($Checkout[0] -ne $WorkshopDir) {throw 'expected Block & Brush'}
    Push-Location $WorkshopDir
    try { & $Run } finally { Pop-Location }
    Set-Content "$WorkshopDir/versions/$GradleTarget/build/libs/block_and_brush-$GradleTarget-1.jar" 'changed'
} else {
    if ($Kind -ne 'ScriptedClient' -or $Checkout[0] -ne $HammerDir) {throw 'unexpected lock'}
    if ($CachedJar) { Set-Content $CachedJar 'changed' }
    & $Run
}
""")
        write(self.hammer, "scripts/test_hammer.ps1", """
param($WorkshopJar, [ref]$OutputRoot)
if ((Get-Content $WorkshopJar -Raw) -ne 'original') {throw 'read a mutable jar'}
$OutputRoot.Value = $PSScriptRoot
New-Item -ItemType Directory -Force "$PSScriptRoot/hammer" | Out-Null
Set-Content "$PSScriptRoot/hammer/phase-1.log" "Minecraft playtest: all sound muted
Minecraft playtest: mouse capture blocked, window hidden
PLAYTEST shared-wheels phase 1: PASS
PLAYTEST_PROVIDER minecraft 26.3
PLAYTEST_PROVIDER fabricloader 1
PLAYTEST_PROVIDER hammer 1
PLAYTEST_PROVIDER block_and_brush 1"
""")
        cached = write(self.root, "cached.jar", "original")
        evidence = self.root / "output.json"
        cmd = ["pwsh", "-NoProfile", "-File", str(ROOT / "Invoke-SharedWheels.ps1"), "-Target", "26.3",
               "-Loader", "fabric", "-WorkshopDir", str(self.workshop), "-HammerDir", str(self.hammer),
               "-EvidencePath", str(evidence), "-Workspace", str(self.home), "-CachedJar", str(cached),
               "-CachedSha512", hashlib.sha512(b"original").hexdigest()]
        subprocess.run(cmd, check=True)
        self.assertEqual(json.loads(evidence.read_text())["status"], "passed")
        again = subprocess.run(cmd, capture_output=True, text=True)
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("Damaged cached", again.stderr)
        if os.name == "nt":
            write(self.workshop, "gradlew.bat", "@exit /b 0\n")
            write(self.workshop, "versions/26.3-fabric/build/libs/block_and_brush-26.3-fabric-1.jar", "original")
            evidence.unlink()
            subprocess.run(cmd[:-4], check=True)
            self.assertEqual(json.loads(evidence.read_text())["status"], "passed")

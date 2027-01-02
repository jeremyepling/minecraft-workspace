"""Exercise the client adapter without starting Gradle or touching personal profiles."""
import json
from pathlib import Path
import sys
import subprocess
import shutil
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME / "tools"))
import ecosystem
import workbench as wb


class BrineWorkbench(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 required")
    def test_deployment_needs_matching_clients_even_when_revision_unchanged(self):
        script = (HOME / "Sync-Brine.ps1").read_text(encoding="utf8")
        guard = script[script.index("    function Test-BrineClients"):script.index("    $map =", script.index("    function Test-BrineClients"))]
        probe = self.checkout / "check.ps1"
        probe.write_text(guard + """
$ErrorActionPreference = 'Stop'
$version = '0.1.8'
$verified = @{}
$enrolled = @{riverside=$PSScriptRoot}
$extras = '[{"key":"riverside","game":"1.21.1","loader":"neoforge"}]'
$jar = "$PSScriptRoot/mods/brine-1.21.1-neoforge-0.1.8.jar"
$state = "$PSScriptRoot/.playtest-builds"
$null = New-Item -ItemType Directory -Path "$PSScriptRoot/mods",$state
if (Test-BrineClients $enrolled.Keys) { throw 'missing jar' }
Set-Content $jar 'build'
$verified[(Split-Path $jar -Leaf)] = (Get-FileHash $jar -Algorithm SHA512).Hash
(Get-FileHash $jar -Algorithm SHA512).Hash | Set-Content "$state/brine.sha512"
if (!(Test-BrineClients $enrolled.Keys)) { throw 'valid client' }
Set-Content "$state/brine.pending.jar" 'pending'
if (Test-BrineClients $enrolled.Keys) { throw 'pending install' }
Remove-Item -LiteralPath "$state/brine.pending.jar"
Set-Content $jar 'changed'
if (Test-BrineClients $enrolled.Keys) { throw 'wrong digest' }
$extras = @(@{key="riverside";game="1.21.1";loader="neoforge";automatic=$true;file=(Split-Path $jar -Leaf);
    sha512=(Get-FileHash $jar -Algorithm SHA512).Hash;version=$version}) | ConvertTo-Json
Remove-Item -LiteralPath "$state/brine.sha512"
if (Test-BrineClients $enrolled.Keys) { throw 'self-reported automatic hash' }
$verified[(Split-Path $jar -Leaf)] = (Get-FileHash $jar -Algorithm SHA512).Hash
if (!(Test-BrineClients $enrolled.Keys)) { throw 'verified automatic client should not require a receipt' }
Set-Content $jar 'modified'
if (Test-BrineClients $enrolled.Keys) { throw 'changed auto client' }
""")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(probe)], check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.checkout = Path(temp.name) / "brine"
        self.pack = self.checkout / "pack-client"
        for filename in ["scripts/Build-PackClient.ps1", "pack-client/src/fabric/resources/fabric.mod.json",
                         "pack-client/src/neoforge/resources/META-INF/neoforge.mods.toml"]:
            path = self.checkout / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"id": "brine"}))
        (self.pack / "version.txt").write_text("0.1.8")
        self.pins = self.pack / "shared.gradle"
        self.pins.write_text("\n".join(f"    '{game}': [neo:'x', fabric:'y']," for game in ecosystem.supported_games()))

    def test_shared_matrix(self):
        targets = ecosystem.declared_targets(self.checkout)
        self.assertEqual(len(targets), 2 * len(ecosystem.supported_games()))
        self.assertEqual(ecosystem.mod_metadata(self.checkout), dict(mod_id="brine", mod_version="0.1.8"))
        with patch.object(wb, "HOME", self.checkout.parent / "workspace"), patch.object(wb, "catalog",
                return_value=({"brine": dict(key="brine", kind="client", modId="brine", profiles=True,
                                             targets=targets, checkout="brine")}, [])), patch("workbench_ownership.review"):
            self.assertEqual(wb.plan("brine", "Iterate")["targets"], ["1.21.1-neoforge"])
            tasks = wb.plan("brine", "Full")["tasks"]
            self.assertEqual(sum("Build-PackClient" in task for task in tasks), len(targets))
            self.assertEqual(sum("node " in task for task in tasks), 1)
        self.pins.write_text(self.pins.read_text().replace("neo:'x'", "", 1))
        self.assertTrue(any("neoforge" in issue for issue in ecosystem.parity_issues(
            self.checkout, ecosystem.declared_targets(self.checkout), ecosystem.supported_games())))

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_scheduled_runtime_resolves_without_install_location(self):
        workspace = self.checkout.parent / "workspace with spaces"
        workspace.mkdir()
        launcher = (HOME / "Start-BrineTask.ps1").read_text(encoding="utf8")
        # Run the actual resolver without launching a shell, Node or Codex.
        (workspace / "launcher.ps1").write_text(launcher.replace(
            "    if ($Check) {", "    if ($Check) { return @($node, $codex)\n"))
        probe = workspace / "probe.ps1"
        probe.write_text(r"""
$ErrorActionPreference='Stop'
$env:ProgramFiles=$PSScriptRoot
$env:LOCALAPPDATA=$PSScriptRoot
function Get-Command { param($Name,$CommandType,$ErrorAction) }
function Get-AppxPackage {
    param($Name='*')
    foreach ($id in 'OpenAI.Codex','OpenAI.CodexPrimaryRuntime.v1') {
        if ($id -notlike $Name) { continue }
        foreach ($version in 1,2) {
            $app=[pscustomobject]@{Name=$id; Version=$version; PackageFullName="$id-$version"}
            Add-Member -InputObject $app -MemberType ScriptProperty -Name InstallLocation -Value {
                throw 'Never read this property from a scheduled task'
            }
            $app
        }
    }
}
$node=Join-Path $PSScriptRoot 'WindowsApps/OpenAI.CodexPrimaryRuntime.v1-2/dependencies/node/bin/node.exe'
$codex=Join-Path $PSScriptRoot 'WindowsApps/OpenAI.Codex-2/app/resources/codex.exe'
foreach ($path in $node,$codex) { New-Item -ItemType File -Path $path -Force | Out-Null }
$resolved=& "$PSScriptRoot/launcher.ps1" -Check
if ($resolved.Count -ne 2 -or $resolved[0] -ne $node -or $resolved[1] -ne $codex) { throw 'Runtime resolution failed' }
""")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(probe)], check=True, timeout=20)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_listener_status_distinguishes_stalled_wrapper_and_old_revision(self):
        workspace = self.checkout.parent / "workspace"
        workspace.mkdir()
        shutil.copyfile(HOME / "Sync-Brine.ps1", workspace / "Sync-Brine.ps1")
        base = self.checkout / "local/pack-deploy"
        base.mkdir(parents=True)
        (base / "installed.txt").write_text("a" * 40)
        probe = workspace / "probe.ps1"
        probe.write_text(r"""
$ErrorActionPreference='Stop'
function Get-ScheduledTask { param($TaskName,$ErrorAction) [pscustomobject]@{State='Running'} }
function Get-CimInstance {
    param($ClassName,$Filter)
    foreach ($item in $global:versions) {
        [pscustomobject]@{CommandLine="node.exe $item"}
    }
}
$base=Join-Path (Split-Path $PSScriptRoot) 'brine/local/pack-deploy'
$global:versions=@((Join-Path $base ('b'*40) 'scripts/pack-voice.mjs'))
foreach ($count in 0,1,2) {
    $result=& "$PSScriptRoot/Sync-Brine.ps1" -Status -WarningAction SilentlyContinue
    if ($result -notcontains "Brine listeners on installed revision: $count") { throw "Wrong listener count $count" }
    $global:versions+=Join-Path $base ('a'*40) 'scripts/pack-voice.mjs'
}
""")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(probe)], check=True, timeout=20)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_listener_does_not_restart_a_legacy_snapshot(self):
        workspace = self.checkout.parent / "workspace"
        workspace.mkdir()
        script = workspace / "Sync-Brine.ps1"
        shutil.copyfile(HOME / script.name, script)
        base = self.checkout / "local/pack-deploy"
        rev = "a" * 40
        host = base / rev / "scripts"
        host.mkdir(parents=True)
        (base / "installed.txt").write_text(rev)
        (host / "pack-voice.mjs").write_text("process.exit(1)")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(script), "-Listen"], check=True)

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows PowerShell 7 required")
    def test_task_hosts_without_registering_jobs(self):
        workspace = self.checkout.parent / "workspace with spaces"
        workspace.mkdir()
        script = workspace / "Sync-Brine.ps1"
        source = (HOME / script.name).read_text()
        # Exercise only registration with inert task cmdlets. Never deploy a real profile.
        source = source.split('$null = New-Item -ItemType Directory -Path $base', 1)[0]
        for verb in ("Get", "Register"):
            source = source.replace(verb + "-ScheduledTask", verb + "-FixtureTask")
        self.assertNotIn("Register-ScheduledTask", source)
        self.assertNotIn("Build-PlaytestMod", source)
        script.write_text(source)
        probe = workspace / "probe.ps1"
        probe.write_text(r"""
$ErrorActionPreference='Stop'
$env:LOCALAPPDATA=$PSScriptRoot
function Register-FixtureTask { param($TaskName,$Action,$Trigger,$Settings,$Principal,[switch]$Force)
    $global:actions[$TaskName]=$Action
}
function Get-FixtureTask { param($TaskName,$TaskPath,$ErrorAction)
    if ($global:actions.ContainsKey($TaskName)) { [pscustomobject]@{Actions=@($global:actions[$TaskName])} }
}
function Get-Command { param($Name,$CommandType,$ErrorAction)
    [pscustomobject]@{Source='C:\Python\pythonw.exe'}
}
$global:actions=@{}
& "$PSScriptRoot\Sync-Brine.ps1" -InstallTasks
if ($actions.Count -ne 2) { throw 'Expected two tasks' }
foreach ($a in $actions.Values) {
    if ($a.Execute -ne 'C:\Python\pythonw.exe' -or $a.Arguments -notmatch 'CREATE_NO_WINDOW') { throw 'Fallback' }
}
$dir=New-Item -ItemType Directory -Force "$PSScriptRoot\PCMaintenance\BackgroundTasks"
New-Item -ItemType File "$dir\BackgroundPowerShell7.exe" | Out-Null
& "$PSScriptRoot\Sync-Brine.ps1" -InstallTasks
foreach ($task in $actions.Keys) {
    $a=$actions[$task]
    if ($a.Execute -ne "$dir\BackgroundPowerShell7.exe" -or !$a.Arguments.Contains('Start-BrineTask.ps1"')) { throw 'Launcher' }
    if ($a.Arguments.EndsWith(' -Listen') -ne ($task -like '*pack voice')) { throw 'Mode' }
}
""")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(probe)], check=True)

    def test_client_jar_identity(self):
        target = "26.3-fabric"
        jar = ecosystem.package_path(self.checkout, target, "brine.jar")
        self.assertEqual(jar, self.pack / "build/libs/brine.jar")
        self.assertEqual(ecosystem.build_path(self.checkout, target), self.pack / "build" / target)
        jar.parent.mkdir(parents=True)
        for mod_id in ("brine", "worldstudio_menu"):
            with ZipFile(jar, "w") as z:
                z.writestr("brine.properties", "loader=fabric\nminecraft=26.3\nversion=0.1.8")
                z.writestr("dev/brine/pack/BrineFabric.class", b"")
                z.writestr("fabric.mod.json", json.dumps(dict(id=mod_id, version="0.1.8", environment="client",
                                                              depends={"minecraft": "26.3"})))
            if mod_id == "brine":
                ecosystem.verify_package(jar, "brine", target, "0.1.8")
            else:
                with self.assertRaises(ValueError):
                    ecosystem.verify_package(jar, "brine", target, "0.1.8")
            with self.assertRaises(ValueError):
                ecosystem.verify_package(jar, "brine", "26.4.1-fabric", "0.1.8")

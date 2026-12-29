#Requires -Version 7
[CmdletBinding()]
param([switch]$Listen, [switch]$Check)
$ErrorActionPreference = 'Stop'
$logs = Join-Path (Split-Path $PSScriptRoot) 'minecraft-world-studio\local\pack-deploy'
try {
    # Store apps install into versioned directories. Task Scheduler does not inherit the Codex terminal PATH.
    $packages = @(Get-AppxPackage | Where-Object { $_.Name -like 'OpenAI.Codex*' } | Sort-Object Version -Descending)
    function Find-StudioExecutable($Name, $Package, $Relative) {
        $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command -and $command.Source -notlike "$env:LOCALAPPDATA\Microsoft\WindowsApps\*") { return $command.Source }
        foreach ($app in $packages) {
            if ($app.Name -notlike $Package) { continue }
            $path = Join-Path $app.InstallLocation $Relative
            if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
        }
        throw "No installed World Studio runtime for $Name"
    }
    $shell = Join-Path $PSHOME 'pwsh.exe'
    $arguments = @('-NoProfile','-NonInteractive','-File',"$PSScriptRoot\Sync-WorldStudio.ps1")
    if ($Listen -or $Check) {
        $node = Find-StudioExecutable 'node.exe' 'OpenAI.CodexPrimaryRuntime*' 'dependencies\node\bin\node.exe'
        $codex = Find-StudioExecutable 'codex.exe' 'OpenAI.Codex' 'app\resources\codex.exe'
        $env:Path = (Split-Path $node) + ';' + (Split-Path $codex) + ';' + $env:Path
        $arguments += '-Listen'
    }
    if ($Check) {
        & $shell -NoProfile -NonInteractive -Command '$PSVersionTable.PSVersion.ToString()'
        & $node --version
        & $codex --version
        exit $LASTEXITCODE
    }
    & $shell @arguments
    if ($LASTEXITCODE -ne 0) { throw "Studio task exited with status $LASTEXITCODE." }
} catch {
    $kind = if ($Listen) { 'voice' } else { 'profiles' }
    if (Test-Path $logs) { Set-Content -LiteralPath "$logs\$kind-error.txt" -Value ((Get-Date -Format o) + ' ' + $_.Exception.Message) }
    throw
}

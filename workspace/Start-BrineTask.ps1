#Requires -Version 7
[CmdletBinding()]
param([switch]$Listen, [switch]$Check)
$ErrorActionPreference = 'Stop'
$logs = Join-Path (Split-Path $PSScriptRoot) 'brine\local\pack-deploy'
try {
    function Find-BrineExecutable($Name, $Package, $Relative) {
        $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command -and $command.Source -notlike "$env:LOCALAPPDATA\Microsoft\WindowsApps\*") { return $command.Source }
        # Reading the lazy AppX InstallLocation property can hang indefinitely
        # at interactive logon. Resolve current package identities without it.
        $store = Join-Path $env:ProgramFiles 'WindowsApps'
        $packages = Get-AppxPackage -Name $Package | Sort-Object Version -Descending
        foreach ($app in $packages) {
            $path = Join-Path $store $app.PackageFullName $Relative
            if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
        }
        throw "No installed brine runtime for $Name"
    }
    $shell = Join-Path $PSHOME 'pwsh.exe'
    $arguments = @('-NoProfile','-NonInteractive','-File',"$PSScriptRoot\Sync-Brine.ps1")
    if ($Listen -or $Check) {
        $node = Find-BrineExecutable 'node.exe' 'OpenAI.CodexPrimaryRuntime*' 'dependencies\node\bin\node.exe'
        $codex = Find-BrineExecutable 'codex.exe' 'OpenAI.Codex' 'app\resources\codex.exe'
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
    if ($LASTEXITCODE -ne 0) { throw "Brine task exited with status $LASTEXITCODE." }
} catch {
    $kind = if ($Listen) { 'voice' } else { 'profiles' }
    if (Test-Path $logs) { Set-Content -LiteralPath "$logs\$kind-error.txt" -Value ((Get-Date -Format o) + ' ' + $_.Exception.Message) }
    throw
}

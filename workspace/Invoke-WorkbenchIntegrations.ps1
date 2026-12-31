#Requires -Version 7
<#
.SYNOPSIS
Run the Workbench checks affected by one standalone feature before merging it.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Mod,
    [Parameter(Mandatory)][ValidatePattern('^feature/[^ ]+$')][string]$Branch,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$folder = [IO.Directory]::CreateDirectory("$PSScriptRoot/.workbench/integrations").FullName
$options = @('integration-change', $Mod, '--branch', $Branch, '--run', '--prepare')
if ($Offline) { $options += '--offline' }
$log = Join-Path $folder ("change-{0}.log" -f [guid]::NewGuid().ToString('N'))
# Keep the JSON receipt separate from the launch preview and Python diagnostics.
& python -B "$PSScriptRoot/tools/workbench.py" @options 2>&1 | ForEach-Object {
    if ($_ -is [System.Management.Automation.ErrorRecord]) {
        if ($_.ToString().StartsWith('Workbench plan for ')) { Write-Host $_ }
        else { $_.ToString() }
    } else { $_ }
} | Set-Content -LiteralPath $log -Encoding utf8
if ($LASTEXITCODE) { throw "Integration checks blocked the merge. See $log" }
$result = Get-Content -LiteralPath $log -Raw | ConvertFrom-Json
if (!$result.passed) { throw "Missing successful integration result. See $log" }
$passed = @($result.items | Where-Object status -eq 'PASS').Count
$skipped = @($result.items | Where-Object status -eq 'UNAVAILABLE').Count
Write-Output "Workbench integrations for $Mod $Branch ran or reused $passed passing checks. $skipped unavailable. $log"

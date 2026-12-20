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
$options = @('integration-change', $Mod, '--branch', $Branch, '--run')
if ($Offline) { $options += '--offline' }
$log = Join-Path $folder ("change-{0}.log" -f [guid]::NewGuid().ToString('N'))
& python -B "$PSScriptRoot/tools/workbench.py" @options *> $log
if ($LASTEXITCODE) { throw "Integration checks blocked the merge. See $log" }
$result = Get-Content -LiteralPath $log -Raw | ConvertFrom-Json
if (!$result.passed) { throw "Missing successful integration result. See $log" }
$passed = @($result.items | Where-Object status -eq 'PASS').Count
$skipped = @($result.items | Where-Object status -eq 'UNAVAILABLE').Count
Write-Output "Workbench integrations for $Mod $Branch ran or reused $passed passing checks. $skipped unavailable. $log"

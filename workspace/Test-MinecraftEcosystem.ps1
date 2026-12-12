#Requires -Version 7.2
<#
.SYNOPSIS
Validate layout and pinned toolkit sources. Optionally require current build and scenario evidence.
#>
param(
    [string]$Target='26.1.2',
    [ValidateSet('neoforge','fabric')][string]$Loader='neoforge',
    [switch]$Profiles,
    [switch]$RequireEvidence,
    [switch]$CheckJars
)
$ErrorActionPreference='Stop'
$rows = & "$PSScriptRoot/Get-MinecraftHealth.ps1" -Target $Target -Loader $Loader -Profiles:$Profiles
$rows
$blocked = $rows | Where-Object {
    $_.status -eq 'FAIL' -or (($_.check -like 'installed/*' -or $RequireEvidence) -and $_.status -ne 'PASS')
}
if ($blocked) { throw "Review these checks: $($blocked.check -join ', ')" }
if ($CheckJars) { & "$PSScriptRoot/Sync-MinecraftToolkit.ps1" -CheckJars }

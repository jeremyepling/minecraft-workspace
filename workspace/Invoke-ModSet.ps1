#Requires -Version 7
[CmdletBinding()]
param(
    [switch]$RequireMouseCapture,
    [ValidatePattern('^\d+\.\d+(?:\.\d+)?$')][string]$Target = '26.3',
    [ValidateSet('neoforge','fabric')][string]$Loader = 'fabric',
    [Parameter(Mandatory)][ValidateSet('assembleDevMods','runGameTestServer','runClient')][string]$Task,
    [string]$CoreDir,
    [string]$HammerDir,
    [string]$FrenchiesDir,
    [string]$WorkshopDir,
    [switch]$SkipPlaytestSync,
    [string]$GameTestFilter,
    [switch]$DryRun,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$projects = (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects
$overrides = @{ hammer=$HammerDir; frenchies=$FrenchiesDir; 'builders-workshop'=$WorkshopDir; florafauna=$CoreDir }
$members = @($projects | Where-Object kind -eq 'mod' | Sort-Object { $_.key -ne 'florafauna' })
$paths = @()
$options = @('-PdevMods=all', ":${Target}-${Loader}:$Task")
foreach ($member in $members) {
    $dir = $overrides[$member.key]
    if (!$dir) { $dir = Join-Path $root $member.checkout }
    $path = (Resolve-Path -LiteralPath $dir).Path
    if (!(Test-Path -LiteralPath "$path/versions/$Target-$Loader/gradle.properties")) {
        throw "Missing $Target-$Loader in $path. Use a matching checkout for $($member.key)."
    }
    $paths += $path
    if ($member.key -ne 'florafauna') { $options += "-P$($member.key)Dir=$path" }
}
if ($SkipPlaytestSync) { $options += '-PskipPlaytestSync' }
if ($GameTestFilter) {
    if ($Task -ne 'runGameTestServer') { throw 'Choose runGameTestServer to use a GameTest filter.' }
    $options += "-PgameTestFilter=$GameTestFilter"
}
if ($DryRun) { $options += '--dry-run' }
if ($Offline) { $options += '--offline' }
$kind = if ($DryRun) { 'Build' } elseif ($Task -eq 'runClient') { 'Client' } elseif ($Task -eq 'runGameTestServer') { 'Headless' } else { 'Build' }
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -GradleTarget "$Target-$Loader" -Kind $kind -RequireMouseCapture:$RequireMouseCapture -Checkout $paths -Run {
    & .\gradlew.bat @options
}

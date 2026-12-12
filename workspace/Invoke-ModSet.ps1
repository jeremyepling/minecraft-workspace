#Requires -Version 7
[CmdletBinding()]
param(
    [switch]$RequireMouseCapture,
    [ValidateSet('1.21.1','26.1.2','26.3','26.4')][string]$Target = '26.1.2',
    [ValidateSet('neoforge','fabric')][string]$Loader = 'neoforge',
    [Parameter(Mandatory)][ValidateSet('assembleDevMods','runGameTestServer','runClient')][string]$Task,
    [string]$CoreDir,
    [string]$HammerDir,
    [string]$FrenchiesDir,
    [string]$WorkshopDir,
    [switch]$SkipPlaytestSync,
    [string]$GameTestFilter,
    [string]$PreviewNeoVersion,
    [switch]$DryRun,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
if ($Target -eq '26.4' -and $Loader -eq 'neoforge' -and !$PreviewNeoVersion) {
    throw 'The 26.4 preview needs -PreviewNeoVersion with a NeoForge build for Minecraft 26.4-snapshot-10.'
}
if ($PreviewNeoVersion -and ($Target -ne '26.4' -or $Loader -ne 'neoforge')) {
    throw 'Use -PreviewNeoVersion with the 26.4 NeoForge target.'
}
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
    $paths += $path
    if ($member.key -ne 'florafauna') { $options += "-P$($member.key)Dir=$path" }
}
if ($SkipPlaytestSync) { $options += '-PskipPlaytestSync' }
if ($PreviewNeoVersion) { $options += "-PpreviewNeoVersion=$PreviewNeoVersion" }
if ($GameTestFilter) {
    if ($Task -ne 'runGameTestServer') { throw 'Choose runGameTestServer to use a GameTest filter.' }
    $options += "-PgameTestFilter=$GameTestFilter"
}
if ($DryRun) { $options += '--dry-run' }
if ($Offline) { $options += '--offline' }
$kind = if ($DryRun) { 'Build' } elseif ($Task -eq 'runClient') { 'Client' } elseif ($Task -eq 'runGameTestServer') { 'Headless' } else { 'Build' }
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind $kind -RequireMouseCapture:$RequireMouseCapture -Checkout $paths -Run {
    & .\gradlew.bat @options
}

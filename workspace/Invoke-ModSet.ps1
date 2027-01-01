#Requires -Version 7
[CmdletBinding()]
param(
    [switch]$RequireMouseCapture,
    [ValidatePattern('^\d+\.\d+(?:\.\d+)?$')][string]$Target = '1.21.1',
    [ValidateSet('neoforge','fabric')][string]$Loader = 'neoforge',
    [Parameter(Mandatory)][ValidateSet('assembleDevMods','runGameTestServer','runClient','testIntegrations')][string]$Task,
    [string]$CoreDir,
    [string]$HammerDir,
    [string]$FrenchiesDir,
    [string]$WorkshopDir,
    [switch]$SkipPlaytestSync,
    [switch]$UseSourceCheckouts,
    [ValidateSet('all','companions','shared-wheels')][string]$Scenario = 'all',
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
    $overrides[$member.key] = $path
    if ($member.key -ne 'florafauna') { $options += "-P$($member.key)Dir=$path" }
}
if ($SkipPlaytestSync) { $options += '-PskipPlaytestSync' }
if ($GameTestFilter) {
    if ($Task -ne 'runGameTestServer') { throw 'Choose runGameTestServer to use a GameTest filter.' }
    $options += "-PgameTestFilter=$GameTestFilter"
}
if ($Task -eq 'testIntegrations' -and ($DryRun -or $RequireMouseCapture -or $UseSourceCheckouts)) {
    throw 'Scripted integrations always use protected input and staged checkouts. Choose a different task for a Gradle dry run.'
}
if (!$DryRun -and !$UseSourceCheckouts -and $Task -ne 'assembleDevMods') {
    $canonical = 'testIntegrations','runClient','runGameTestServer' | Where-Object { $_ -eq $Task }
    $launch = @($canonical, $Target, $Loader.ToLowerInvariant(), $overrides.florafauna,
                $overrides['builders-workshop'], $overrides.hammer, $overrides.frenchies)
    if ($Task -eq 'testIntegrations') { $launch += '-Scenario', $Scenario }
    if ($SkipPlaytestSync -and $Task -ne 'testIntegrations') { $launch += '-SkipPlaytestSync' }
    if ($GameTestFilter) { $launch += '-GameTestFilter', $GameTestFilter }
    if ($RequireMouseCapture) { $launch += '-RequireMouseCapture' }
    if ($Offline) { $launch += '-Offline' }
    & python -B "$PSScriptRoot/tools/workbench_modset.py" @launch
    if ($LASTEXITCODE) { throw "Four-mod check failed for $Target-$Loader." }
    return
}
if ($DryRun) { $options += '--dry-run' }
if ($Offline) { $options += '--offline' }
$kind = if ($DryRun) { 'Build' } elseif ($Task -eq 'runClient') { 'Client' } elseif ($Task -eq 'runGameTestServer') { 'Headless' } else { 'Build' }
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -GradleTarget "$Target-$Loader" -Kind $kind -RequireMouseCapture:$RequireMouseCapture -Checkout $paths -Run {
    & .\gradlew.bat @options
}

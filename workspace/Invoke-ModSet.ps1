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
function Get-ModCheckout([string]$mod) {
    $main = Join-Path $root "$mod/main"
    if ($Target -eq '26.1.2' -and (Test-Path -LiteralPath "$main/versions/$Target-$Loader/gradle.properties")) {
        return $main
    }
    $featureLine = ($Target.Split('.')[0..1] -join '.')
    $numbered = Join-Path $root "$mod/worktrees/$featureLine"
    if (Test-Path -LiteralPath "$numbered/versions/$Target-$Loader/gradle.properties") {
        return $numbered
    }
    if (Test-Path -LiteralPath "$main/versions/$Target-$Loader/gradle.properties") {
        return $main
    }
    return Join-Path $root "$mod/$Target"
}
if (!$CoreDir) { $CoreDir = Get-ModCheckout 'florafauna' }
if (!$HammerDir) { $HammerDir = Get-ModCheckout 'hammer' }
if (!$FrenchiesDir) { $FrenchiesDir = Get-ModCheckout 'frenchies' }
$paths = @($CoreDir,$HammerDir,$FrenchiesDir | ForEach-Object { (Resolve-Path -LiteralPath $_).Path })
$options = @('-PdevMods=all', "-PhammerDir=$($paths[1])", "-PfrenchiesDir=$($paths[2])", ":${Target}-${Loader}:$Task")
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

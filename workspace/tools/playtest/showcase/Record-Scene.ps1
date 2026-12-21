#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Checkout,
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][ValidateSet('hammer','builders-workshop','florafauna','frenchies')][string]$Mod,
    [Parameter(Mandatory)][ValidateSet('throw-input','stair-outline','powers','MaterialPreviewOnly','BoxOnly','onboarding','pods','recovery','adventure','weather','delivery','couriermedia')][string]$Scene,
    [ValidateRange(0,600)][int]$Delay = 0,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$workspace = (Resolve-Path "$PSScriptRoot/../../..").Path
$Destination = (Resolve-Path -LiteralPath $Destination).Path
$courier = $Mod -eq 'frenchies' -and $Scene -eq 'couriermedia'
if (!$courier) {
    $jar = Join-Path $Destination 'recorder.jar'
    $classes = Join-Path $Destination 'classes'
    javac --release 25 -proc:none -d $classes "$PSScriptRoot/Recorder.java"
    $manifest = Join-Path $Destination 'manifest.txt'
    javac --release 17 -proc:none -d $classes "$PSScriptRoot/Agent.java"
    @('Premain-Class: minecraft.showcase.Agent','Boot-Class-Path: recorder.jar','') | Set-Content -LiteralPath $manifest -Encoding ascii
    jar --create --file $jar --manifest $manifest -C $classes .
}
$settings = @{Target='26.3'; Loader='fabric'; Offline=$Offline.IsPresent}
if ($Mod -eq 'builders-workshop') {
    $runner = 'test_brush.ps1'
    $settings[$Scene] = $true
} else {
    $runner = if ($Mod -eq 'hammer') { 'test_hammer.ps1' } else { 'test_dev_world.ps1' }
    $settings.Scenario = $Scene
    if ($Mod -eq 'florafauna') { $settings.DevMods = 'none' }
    $settings.SourceWorld = Join-Path $workspace "manual-playtests/frenchies-field-day/Base-26.3-fabric-$Mod.zip"
    if (!(Test-Path -LiteralPath $settings.SourceWorld -PathType Leaf)) { throw 'Build the standalone Field Day baseline first.' }
}
& "$workspace/Invoke-MinecraftCheck.ps1" -Kind ScriptedClient -Checkout $Checkout -Run {
    if ($env:MINECRAFT_PLAYTEST_INPUT -ne 'hidden') { throw 'Missing hidden guard' }
    $previousJavaOptions = $env:JAVA_TOOL_OPTIONS
    $previousJavaHome = $env:JAVA_HOME
    try {
        $env:JAVA_HOME = Split-Path (Split-Path (Get-Command javac).Source)
        if (!$courier) { $env:JAVA_TOOL_OPTIONS += ' "-javaagent:' + $jar + '=' + $Destination + '" -Dshowcase.delay=' + $Delay }
        & (Join-Path $Checkout "scripts/$runner") @settings
    } finally {
        $env:JAVA_TOOL_OPTIONS = $previousJavaOptions
        $env:JAVA_HOME = $previousJavaHome
    }
}

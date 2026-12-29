#Requires -Version 7
# Verify the shared wheel binding in a two-mod copy of Field Day.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Target,
    [Parameter(Mandatory)][ValidateSet('fabric','neoforge')][string]$Loader,
    [Parameter(Mandatory)][string]$HammerDir,
    [Parameter(Mandatory)][string]$WorkshopDir,
    [Parameter(Mandatory)][string]$EvidencePath,
    [string]$Workspace = $PSScriptRoot,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$gameTarget = "$Target-$Loader"
$versions = @{}
foreach ($folder in $HammerDir,$WorkshopDir) {
    $props = Get-Content -LiteralPath "$folder/gradle.properties" -Raw | ConvertFrom-StringData
    $versions[$props.mod_id] = $props.mod_version
}
$baseline = "$Workspace/manual-playtests/frenchies-field-day/Base-$gameTarget-block_and_brush+hammer.zip"
if (!(Test-Path -LiteralPath $baseline -PathType Leaf)) {
    throw "Prepare a $gameTarget Field Day baseline for block_and_brush and hammer at $baseline"
}
& "$Workspace/Invoke-MinecraftCheck.ps1" -Kind ScriptedClient -Checkout @($HammerDir,$WorkshopDir) -GradleTarget $gameTarget -Run {
    $options = @("--console=plain","-PskipPlaytestSync",":$($gameTarget):assemble")
    if ($Offline) { $options += '--offline' }
    Push-Location -LiteralPath $WorkshopDir
    try {
        & .\gradlew.bat @options
        if ($LASTEXITCODE) { throw "Could not assemble Block & Brush for $gameTarget" }
    } finally { Pop-Location }
    $jar = "$WorkshopDir/versions/$gameTarget/build/libs/block_and_brush-$gameTarget-$($versions.block_and_brush).jar"
    $runRoot = $null
    & "$HammerDir/scripts/test_hammer.ps1" -Target $Target -Loader $Loader -Scenario shared-wheels -Offline:$Offline `
        -WorkshopJar $jar -SourceWorld $baseline -OutputRoot ([ref]$runRoot)
    $log = "$runRoot/hammer/phase-1.log"
    $text = Get-Content -LiteralPath $log -Raw
    foreach ($needle in 'Minecraft playtest: all sound muted','Minecraft playtest: mouse capture blocked, window hidden','PLAYTEST shared-wheels phase 1: PASS') {
        if (!$text.Contains($needle)) { throw "Missing $needle in $log" }
    }
    if ($text.Contains('window hidden (SDL)') -and !$text.Contains('SDL mouse capture and warping blocked')) {
        throw "Missing SDL guard in $log"
    }
    $loaded = @{}
    foreach ($hit in [regex]::Matches($text,'PLAYTEST_PROVIDER (\w+) (\S+)')) {
        $loaded.Add($hit.Groups[1].Value,$hit.Groups[2].Value)
    }
    $loaderId = if ($Loader -eq 'fabric') { 'fabricloader' } else { 'neoforge' }
    if ($loaded.minecraft -cne $Target -or !$loaded[$loaderId] -or $loaded.frenchies -or $loaded.florafauna) {
        throw "Unexpected runtime in $log"
    }
    foreach ($id in 'hammer','block_and_brush') {
        if (!$versions[$id] -or $loaded[$id] -cne $versions[$id]) { throw "Unexpected $id version in $log" }
    }
    $phase = @{status='passed'; logs=@($log); providers=$loaded}
    $result = @{minecraft=$Target; loader=$Loader; loaderVersion=$loaded[$loaderId]; status='passed'
                scenarios=@{'shared-wheels'=$phase}}
    $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $EvidencePath -Encoding utf8NoBOM
}

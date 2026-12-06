#Requires -Version 5.1
[CmdletBinding()]
param([Parameter(Mandatory)][string]$TestRoot)

$ErrorActionPreference = 'Stop'
$script = Join-Path (Split-Path -Parent $PSScriptRoot) 'Copy-PlaytestWorlds.ps1'
$root = Join-Path ([IO.Path]::GetFullPath($TestRoot)) ('world-copies-' + [guid]::NewGuid().ToString('N'))
$parameters = @{
    NeoForgeProfile = Join-Path $root 'NeoForge'
    FabricProfile = Join-Path $root 'Fabric'
    StateDirectory = Join-Path $root 'state'
}
$neoForgeSaves = Join-Path $parameters.NeoForgeProfile 'saves'
$fabricSaves = Join-Path $parameters.FabricProfile 'saves'

function New-TestSave([string]$Saves, [string]$Name, [string]$Contents) {
    $path = Join-Path $Saves $Name
    [IO.Directory]::CreateDirectory((Join-Path $path 'region')) | Out-Null
    [IO.File]::WriteAllText((Join-Path $path 'session.lock'), 'lock')
    [IO.File]::WriteAllText((Join-Path $path 'level.dat'), 'level')
    [IO.File]::WriteAllText((Join-Path $path 'region/r.0.0.mca'), $Contents)
    $path
}

function Assert-Contents([string]$World, [string]$Contents) {
    if ([IO.File]::ReadAllText((Join-Path $World 'region/r.0.0.mca')) -ne $Contents) {
        throw "Unexpected world contents in $World"
    }
}

function Assert-Missing([string]$LiteralPath) {
    if (Test-Path -LiteralPath $LiteralPath) {
        throw "Unexpected file or directory at $LiteralPath"
    }
}

try {
    New-TestSave $neoForgeSaves 'Existing' 'keep' | Out-Null
    New-TestSave $fabricSaves 'Existing Fabric' 'keep' | Out-Null
    $collision = New-TestSave $fabricSaves 'Same name' 'Fabric original'
    & $script @parameters -Action Initialize
    $neoForgeWorld = New-TestSave $neoForgeSaves 'Same name' 'NeoForge original'
    $fabricWorld = New-TestSave $fabricSaves 'New [Fabric] world' 'Fabric new'
    $lock = [IO.File]::Open((Join-Path $neoForgeWorld 'session.lock'), 'Open', 'ReadWrite', 'ReadWrite')
    try {
        & $script @parameters -Action Once
        Assert-Missing (Join-Path $fabricSaves 'Same name (from NeoForge)')
        Assert-Contents (Join-Path $neoForgeSaves 'New [Fabric] world') 'Fabric new'
    } finally {
        $lock.Dispose()
    }
    $fabricCopy = Join-Path $fabricSaves 'Same name (from NeoForge)'
    & $script @parameters -Action Once
    Assert-Contents $collision 'Fabric original'
    Assert-Contents $fabricCopy 'NeoForge original'
    Assert-Missing (Join-Path $fabricCopy 'session.lock')
    Assert-Missing (Join-Path $fabricSaves 'Existing')
    Assert-Missing (Join-Path $neoForgeSaves 'Existing Fabric')

    [IO.File]::WriteAllText((Join-Path $neoForgeWorld 'region/r.0.0.mca'), 'NeoForge progress')
    [IO.File]::WriteAllText((Join-Path $fabricCopy 'region/r.0.0.mca'), 'Fabric progress')
    [IO.File]::WriteAllText((Join-Path $fabricCopy 'session.lock'), 'lock from first Fabric load')
    $renamedCopy = Join-Path $fabricSaves 'Renamed Fabric copy'
    [IO.Directory]::Move($fabricCopy, $renamedCopy)
    & $script @parameters -Action Once
    Assert-Contents $neoForgeWorld 'NeoForge progress'
    Assert-Contents $renamedCopy 'Fabric progress'
    Assert-Missing (Join-Path $neoForgeSaves 'Renamed Fabric copy')
    Assert-Missing (Join-Path $fabricSaves 'Same name (from NeoForge)')

    [IO.Directory]::Move($neoForgeWorld, (Join-Path $neoForgeSaves 'Renamed NeoForge world'))
    New-TestSave $neoForgeSaves 'Same name' 'New world at reused folder' | Out-Null
    & $script @parameters -Action Once
    Assert-Contents $fabricCopy 'New world at reused folder'
    Assert-Missing (Join-Path $fabricSaves 'Renamed NeoForge world')

    $pendingWorld = New-TestSave $neoForgeSaves 'Interrupted publish' 'pending copy'
    $staging = Join-Path $parameters.FabricProfile '.playtest-world-copies'
    $incoming = New-TestSave $staging 'incoming' 'pending copy'
    [IO.File]::Delete((Join-Path $incoming 'session.lock'))
    $statePath = Join-Path $parameters.StateDirectory 'world-copies.json'
    $state = [IO.File]::ReadAllText($statePath) | ConvertFrom-Json
    $stagedId = [PlaytestWorldDirectory]::GetId($incoming)
    $state.Known = @($state.Known) + [PlaytestWorldDirectory]::GetId($pendingWorld) + $stagedId
    $state.Pending = [pscustomobject]@{ Source = 0; Name = 'Interrupted publish'; StagedId = $stagedId }
    [IO.File]::WriteAllText($statePath, ($state | ConvertTo-Json -Depth 5))
    & $script @parameters -Action Once
    $recovered = Join-Path $fabricSaves 'Interrupted publish'
    Assert-Contents $recovered 'pending copy'
    Assert-Missing $incoming

    # A crash after publication leaves the same ledger on disk and no staging directory.
    [IO.File]::WriteAllText($statePath, ($state | ConvertTo-Json -Depth 5))
    & $script @parameters -Action Once
    Assert-Contents $recovered 'pending copy'
    Assert-Missing (Join-Path $fabricSaves 'Interrupted publish (from NeoForge)')
    if ($null -ne ([IO.File]::ReadAllText($statePath) | ConvertFrom-Json).Pending) {
        throw 'Pending copy was not cleared after recovery.'
    }
    Write-Host 'World-copy checks passed.'
} finally {
    if ([IO.Directory]::Exists($root)) {
        # The test owns only the GUID-named directory it created beneath the supplied parent.
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}

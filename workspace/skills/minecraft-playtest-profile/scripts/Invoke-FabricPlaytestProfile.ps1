#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$PackVersion,
    [string]$OutputDir,
    [string]$CoreDir,
    [string]$HammerDir,
    [string]$FrenchiesDir,
    [string]$Workspace = (Join-Path $PSScriptRoot '../../..'),
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$Workspace = (Resolve-Path -LiteralPath $Workspace).Path
$root = Split-Path -Parent $Workspace
if (!$OutputDir) { $OutputDir = Join-Path $Workspace 'builds/playtest-profiles' }
if (!$CoreDir) { $CoreDir = Join-Path $root 'florafauna/worktrees/26.1' }
if (!$HammerDir) { $HammerDir = Join-Path $root 'hammer/worktrees/26.1' }
if (!$FrenchiesDir) {
    $main = Join-Path $root 'frenchies/main'
    $FrenchiesDir = if (Test-Path -LiteralPath (Join-Path $main 'docs/optional-integrations.md')) {
        $main
    } else {
        Join-Path $root 'frenchies/worktrees/playtest-optional-integrations'
    }
}

$checkouts = @($CoreDir, $HammerDir, $FrenchiesDir | ForEach-Object { (Resolve-Path -LiteralPath $_).Path })
$buildTasks = @(':26.1.2-fabric:jar', ':26.1.2-fabric:jar', ':26.1-fabric:jar')
for ($i = 0; $i -lt $checkouts.Count; $i++) {
    $checkout = $checkouts[$i]
    $buildTask = $buildTasks[$i]
    $revision = git -C $checkout rev-parse --short HEAD
    Write-Host "Source $revision $checkout"
    if (!$SkipBuild) {
        if (git -C $checkout status --porcelain) {
            throw "Local source edits in $checkout. Use a clean checkout or -SkipBuild for a prebuilt jar."
        }
        & (Join-Path $Workspace 'Invoke-MinecraftCheck.ps1') -Kind Build -Checkout $checkout -Run {
            # FloraFauna's Fabric processResources task generates data through its NeoForge sibling.
            & .\gradlew.bat --console=plain -PskipPlaytestSync $buildTask
        }
    }
}

python -B (Join-Path $PSScriptRoot 'export_fabric_mrpack.py') $OutputDir $PackVersion @checkouts --workspace $Workspace

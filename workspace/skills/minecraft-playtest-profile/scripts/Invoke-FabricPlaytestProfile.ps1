#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$PackVersion,
    [string]$OutputDir,
    [string]$CoreDir,
    [string]$HammerDir,
    [string]$FrenchiesDir,
    [Alias('WorldStudioDir')][string]$BrineDir,
    [string]$Workspace = (Join-Path $PSScriptRoot '../../..'),
    [switch]$SkipBuild,
    [Alias('WorkshopDir')][string]$BuildersWorkshopDir
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$Workspace = (Resolve-Path -LiteralPath $Workspace).Path
if (!$OutputDir) { $OutputDir = Join-Path $Workspace 'builds/playtest-profiles' }
$checkouts = & (Join-Path $PSScriptRoot 'Get-ProfileCheckouts.ps1') $Workspace $PSBoundParameters -RequireIntegrations
$arguments = @('-B', (Join-Path $PSScriptRoot 'export_fabric_mrpack.py'), $OutputDir, $PackVersion, '--workspace', $Workspace)
foreach ($key in $checkouts.Keys) {
    $checkout = $checkouts[$key]
    $arguments += "--$key-dir", $checkout
    $revision = git -C $checkout rev-parse --short HEAD
    Write-Host "Source $revision $checkout"
    if (!$SkipBuild) {
        if (git -C $checkout status --porcelain) {
            throw "Local source edits in $checkout. Use a clean checkout or -SkipBuild for a prebuilt jar."
        }
        if ($key -eq 'brine') {
            & (Join-Path $PSScriptRoot 'Build-BrineExport.ps1') $Workspace $checkout '26.1.2' 'fabric'
            continue
        }
        & (Join-Path $Workspace 'Invoke-MinecraftCheck.ps1') -Kind Build -Checkout $checkout -Run {
            # FloraFauna's Fabric processResources task generates data through its NeoForge sibling.
            & .\gradlew.bat --console=plain -PskipPlaytestSync ':26.1.2-fabric:jar'
        }
    }
}

python @arguments

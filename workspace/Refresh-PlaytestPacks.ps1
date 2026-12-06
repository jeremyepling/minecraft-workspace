#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot 'builds/playtest-profiles'),
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Stop'
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
$scripts = Join-Path $PSScriptRoot 'skills/minecraft-playtest-profile/scripts'

function Get-PackVersion([string]$FileName) {
    $path = Join-Path $OutputDir $FileName
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { return '1.0.0' }

    $archive = [IO.Compression.ZipFile]::OpenRead($path)
    try {
        $index = $archive.GetEntry('modrinth.index.json')
        if (!$index) { throw "No pack index in $path." }
        $reader = [IO.StreamReader]::new($index.Open())
        try {
            $version = ($reader.ReadToEnd() | ConvertFrom-Json).versionId
            if (!$version) { throw "No pack version in $path." }
            return $version
        } finally { $reader.Dispose() }
    } finally { $archive.Dispose() }
}

$targets = @(
    @{ Label = 'Minecraft 1.21.11 NeoForge (OpenGL)'; MinecraftVersion = '1.21.11' }
    @{ Label = 'Minecraft 26.1.2 NeoForge (OpenGL)'; MinecraftVersion = '26.1.2' }
    @{ Label = 'Minecraft 26.3 NeoForge (OpenGL and Vulkan)'; MinecraftVersion = '26.3' }
    @{ Label = 'Minecraft 26.1.2 Fabric (OpenGL)'; MinecraftVersion = '26.1.2'; Fabric = $true }
)

for ($i = 0; $i -lt $targets.Count; $i++) {
    Write-Host "$($i + 1). $($targets[$i].Label)"
}
Write-Host 'A. All listed packs'
$selection = (Read-Host 'Choose a pack or press Enter to cancel').Trim()
if (!$selection) { return }
if ($selection -eq 'A') {
    $selected = $targets
} elseif ($selection -match '^[1-4]$') {
    $selected = @($targets[[int]$selection - 1])
} else {
    throw "Unknown selection '$selection'."
}

foreach ($target in $selected) {
    $archive = if ($target.Fabric) { 'Frenchies Playtest 26.1.2 (Fabric).mrpack' }
        else { "Frenchies Playtest $($target.MinecraftVersion) (OpenGL).mrpack" }
    $current = Get-PackVersion $archive
    $version = (Read-Host "Enter the version for $($target.Label) [$current]").Trim()
    $target.PackVersion = if ($version) { $version } else { $current }
}

$action = if ($SkipBuild) { 'Export using prebuilt jars' } else { 'Build and export' }
Write-Host "$action to $OutputDir"
foreach ($target in $selected) { Write-Host "  $($target.Label), pack $($target.PackVersion)" }
if ((Read-Host 'Refresh the selected packs? [y/N]') -ne 'y') { return }

$failures = foreach ($target in $selected) {
    try {
        if ($target.Fabric) {
            & (Join-Path $scripts 'Invoke-FabricPlaytestProfile.ps1') -PackVersion $target.PackVersion `
                -OutputDir $OutputDir -SkipBuild:$SkipBuild | Out-Host
        } else {
            & (Join-Path $scripts 'Invoke-PlaytestProfile.ps1') -Action Refresh -MinecraftVersion $target.MinecraftVersion `
                -PackVersion $target.PackVersion -OutputDir $OutputDir -SkipBuild:$SkipBuild | Out-Host
        }
    } catch {
        "$($target.Label) failed. $($_.Exception.Message)"
    }
}
if ($failures) { throw ($failures -join [Environment]::NewLine) }

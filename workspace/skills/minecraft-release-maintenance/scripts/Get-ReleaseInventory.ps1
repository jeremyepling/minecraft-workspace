#Requires -Version 7
[CmdletBinding()]
param(
    [string]$Root = 'C:\code\minecraft',
    [switch]$PolicyOnly,
    [string]$ApplyCheckout
)

$ErrorActionPreference = 'Stop'
$manifest = (Invoke-WebRequest 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json').Content
if ($manifest -is [byte[]]) { $manifest = [Text.Encoding]::UTF8.GetString($manifest) }
$options = @()
if ($ApplyCheckout) { $options += @('--apply-checkout', (Resolve-Path -LiteralPath $ApplyCheckout).Path) }
$plan = $manifest | & python -B "$PSScriptRoot/patch_policy.py" $Root @options
if ($LASTEXITCODE) { throw 'Minecraft release policy failed.' }
if ($PolicyOnly -or $ApplyCheckout) { return $plan }

$inventory = $plan | ConvertFrom-Json
$fabric = ([xml](Invoke-WebRequest 'https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/maven-metadata.xml').Content).metadata.versioning.versions.version
$neo = ([xml](Invoke-WebRequest 'https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml').Content).metadata.versioning.versions.version
foreach ($entry in $inventory.releases) {
    $number = ($entry.game -split '-')[0]
    $neoPrefix = if ($number -eq '1.21.1') { '21.1.' } elseif (($number -split '\.').Count -eq 2) { "$number.0." } else { "$number." }
    $loaders = @(Invoke-RestMethod "https://meta.fabricmc.net/v2/versions/loader/$($entry.game)" | ForEach-Object { $_ })
    $entry | Add-Member -NotePropertyMembers @{
        loader = $loaders[0].loader.version
        apiCandidate = $fabric.Where({ $_.EndsWith("+$number") }) | Select-Object -Last 1
        neoCandidate = $neo.Where({ $_.StartsWith($neoPrefix) }) | Select-Object -Last 1
    }
}
$inventory | ConvertTo-Json -Depth 8

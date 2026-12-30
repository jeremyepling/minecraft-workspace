#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('fabric','neoforge')][string]$Loader,
    [string]$Workspace = $PSScriptRoot,
    [string]$InputZip,
    [string]$Meta,
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
$Loader = $Loader.ToLowerInvariant()
if (!$InputZip) { $InputZip = "$Workspace/.tmp/2612-gameplay/inputs/$Loader.zip" }
$archive = (Resolve-Path -LiteralPath $InputZip).Path
if (!$Meta) {
    $profiles = Get-Item -LiteralPath "$HOME/AppData/Roaming/ModrinthApp/profiles"
    if ($profiles.LinkType) { $profiles = $profiles.ResolveLinkTarget($true) }
    $Meta = Join-Path $profiles.Parent.FullName meta
}
$metadata = (Resolve-Path -LiteralPath $Meta).Path
$launcher = (Resolve-Path -LiteralPath "$Workspace/Invoke-MinecraftCheck.ps1").Path
$probeScript = "$PSScriptRoot/tools/playtest/profile_probe/profile_probe.py"
$privateDir = (New-Item -ItemType Directory -Path "$Workspace/.workbench/profile-probes/$([guid]::NewGuid().ToString('N'))").FullName
$probeArgs = @($Loader, $archive, $privateDir, $metadata)
Write-Host "Private probe $privateDir"
& $launcher -Kind Build -IsolatedRun -MinecraftVersion 26.1.2 -Checkout $privateDir -Run {
    python -B $probeScript prepare @probeArgs
}
if (!$PrepareOnly) {
    foreach ($probePhase in 'fresh','reopen') {
        & $launcher -Kind ScriptedClient -IsolatedRun -Checkout $privateDir -Modpack $archive -PackMode client -Run {
            python -B $probeScript $probePhase @probeArgs
        }
    }
}

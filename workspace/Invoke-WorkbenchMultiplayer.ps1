#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('hammer', 'builders-workshop', 'florafauna')][string]$Mod,
    [switch]$Offline
)

$ErrorActionPreference = 'Stop'

$workspace = $PSScriptRoot
$Mod = $Mod.ToLowerInvariant()
$checkout = (Resolve-Path -LiteralPath (Join-Path $workspace "../$Mod/main")).Path
$options = @()
if ($Offline) { $options += '--offline' }

& "$workspace/Invoke-MinecraftCheck.ps1" -GradleTarget 26.3 -Kind Headless -Checkout $checkout -Run {
    $PSNativeCommandUseErrorActionPreference = $false
    & python -B "$workspace/tools/workbench_multiplayer.py" $Mod @options
    if ($LASTEXITCODE) { throw "Workbench multiplayer check failed for $Mod (exit $LASTEXITCODE)." }
}

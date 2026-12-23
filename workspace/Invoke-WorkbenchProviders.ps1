#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Checkout,
    [Parameter(Mandatory)][ValidatePattern('^\d+\.\d+(\.\d+)?-(fabric|neoforge)$')][string]$Target,
    [Parameter(Mandatory)][string]$Evidence,
    [Parameter(Mandatory)][ValidateSet('providers','lights')][string]$Kind,
    [ValidateSet('sodium')][string]$Renderer,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$options = @($Target, '--evidence', $Evidence)
if ($Offline) { $options += '--offline' }
if ($Kind -eq 'lights') {
    if ($Renderer) { $options += @('--renderer', $Renderer) }
    # The client adapter owns the guarded launch, including world preparation.
    & python -B "$Checkout/scripts/provider_matrix.py" lights @options
} else {
    & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -GradleTarget $Target -Checkout $Checkout -Kind Headless -Run {
        & python -B scripts/provider_matrix.py run @options
    }
}
if ($LASTEXITCODE) { throw "Integration check failed for $Target" }

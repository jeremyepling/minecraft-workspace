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
        $storage = (Get-Content -LiteralPath 'gradle.properties') -match '^mod_id\s*=\s*block_and_brush\s*$'
        $audit = Join-Path $PSScriptRoot 'tools/workbench_storage.py'
        if ($storage) { $fingerprint = & python -B $audit $Target }
        & python -B scripts/provider_matrix.py run @options
        if ($LASTEXITCODE) { throw "Provider checks failed for $Target" }
        if ($storage) { & python -B $audit $Target $fingerprint (Join-Path $Evidence 'result.json') }
    }
}
if ($LASTEXITCODE) { throw "Integration check failed for $Target" }

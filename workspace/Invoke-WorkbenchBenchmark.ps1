#Requires -Version 7
[CmdletBinding()]
param([Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$SourceId)
$ErrorActionPreference = 'Stop'
$workspace = $PSScriptRoot
& "$workspace/Invoke-MinecraftCheck.ps1" -MinecraftVersion 26.3 -Kind Headless -IsolatedRun -Checkout $workspace -Run {
    & python -B "$workspace/tools/workbench_benchmark.py" $SourceId
    if ($LASTEXITCODE) { throw 'Field Day benchmark failed.' }
}

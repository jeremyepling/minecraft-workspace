#Requires -Version 7
# Uses a hash-verified cached jar, private server and one disposable copy.
[CmdletBinding()]
param([Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$SourceId)
$ErrorActionPreference = 'Stop'
$workspace = $PSScriptRoot
& "$workspace/Invoke-MinecraftCheck.ps1" -Kind Headless -IsolatedRun -Checkout $workspace -Run {
    & python -B "$workspace/tools/workbench_persistence.py" $SourceId
    if ($LASTEXITCODE) { throw 'Field Day persistence check failed.' }
}

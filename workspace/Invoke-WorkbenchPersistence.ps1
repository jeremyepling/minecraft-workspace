#Requires -Version 7
# Uses a hash-verified cached jar, private server and one disposable copy.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$SourceId,
    [switch]$TwoPlayers
)
$ErrorActionPreference = 'Stop'
$workspace = $PSScriptRoot
& "$workspace/Invoke-MinecraftCheck.ps1" -MinecraftVersion 26.3 -Kind Headless -IsolatedRun -Checkout $workspace -Run {
    $options = @(if ($TwoPlayers) { '--two-players' })
    & python -B "$workspace/tools/workbench_persistence.py" $SourceId @options
    if ($LASTEXITCODE) { throw 'Field Day persistence check failed.' }
}

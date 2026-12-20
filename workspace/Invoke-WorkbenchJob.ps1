#Requires -Version 7
# Private worker. A queued ID is the only input. Keep ownership if the dispatcher exits.
[CmdletBinding()]
param([Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{32}$')][string]$Id)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$entry = Join-Path $PSScriptRoot 'tools/workbench_queue.py'
$directory = Join-Path $PSScriptRoot ".workbench/runs/$Id"
$lease = [IO.File]::Open((Join-Path $directory 'worker.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $spec = & python -B $entry $Id load | ConvertFrom-Json
    try {
        if ($spec.kind -eq 'parity') {
            & "$PSScriptRoot/Invoke-MinecraftParity.ps1" -Checkout $spec.checkout -Scope $spec.scope -Offline:$spec.offline -QueueId $Id
        } elseif ($spec.kind -in 'verify','prepare') {
            # Only immutable artifacts and private outputs. Never run Gradle here.
            & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Checkout $directory -Kind Headless -IsolatedRun -Run {
                & python -B $entry $Id start $workbenchLockMilliseconds
                & python -B $entry $Id copy
            }
        } else { throw "Unknown Workbench job kind" }
        & python -B $entry $Id pass
    } catch {
        Write-Host $_.Exception.Message
        & python -B $entry $Id fail
        throw
    }
} finally {
    $lease.Dispose()
}

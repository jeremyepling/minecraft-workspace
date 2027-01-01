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
        } elseif ($spec.kind -eq 'project') {
            if ($spec.mod -in 'minecraft-toolkit','wands') {
                $javaTargets = if ($spec.mod -eq 'wands') { $spec.targets } else { @('26.3-fabric') }
                & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -JobId $Id -Kind Build -Checkout $spec.checkout -GradleTarget $javaTargets -Run {
                    & python -B $entry $Id start $workbenchLockMilliseconds
                    [string[]]$tasks = if ($spec.mod -eq 'wands') {
                        foreach ($target in $spec.targets) { ":${target}:build" }
                        '--configure-on-demand'
                    } else { 'build' }
                    & ./gradlew.bat @tasks --offline --console=plain -PskipPlaytestSync
                    if ($LASTEXITCODE) { throw 'Project build failed' }
                    & python -B $entry $Id checked
                }
            } else {
                & python -B $entry $Id start 0
                & python -B $entry $Id offline
            }
        } elseif ($spec.kind -in 'verify','prepare') {
            # Only immutable artifacts and private outputs. Never run Gradle here.
            & python -B $entry $Id start 0
            & python -B $entry $Id copy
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

#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Build','Headless','ScriptedClient','Client')][string]$Kind,
    [Parameter(Mandatory)][string[]]$Checkout,
    [switch]$IsolatedRun,
    [ValidateNotNullOrEmpty()][string]$Modpack,
    [ValidateSet('client','server','pair')][string]$PackMode,
    [ValidateRange(1,86400)][int]$MemoryWaitSeconds = 1800,
    [switch]$RequireMouseCapture,
    [Parameter(Mandatory)][scriptblock]$Run
)
$ErrorActionPreference = 'Stop'
if ($RequireMouseCapture -and $Kind -ne 'Client') {
    throw 'Only -Kind Client can request real mouse capture.'
}
$lockDir = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot '.locks')).FullName
. "$PSScriptRoot/tools/WorkbenchMemory.ps1"
$requestGiB = 0
if ($Modpack -or $PackMode) {
    if (!$Modpack -or !$PackMode) { throw 'Supply both -Modpack and -PackMode.' }
    $PackMode = $PackMode.ToLowerInvariant()
    if (($PackMode -eq 'server' -and $Kind -ne 'Headless') -or
        ($PackMode -ne 'server' -and $Kind -notin 'Client','ScriptedClient')) {
        throw 'Use Headless for a pack server and a guarded client kind for client or pair.'
    }
    $packJson = & python -B "$PSScriptRoot/tools/workbench_packs.py" $Modpack $PackMode
    if ($LASTEXITCODE) { throw 'Modpack memory review required before launch.' }
    $packPlan = $packJson | ConvertFrom-Json
    $requestGiB = [int]$packPlan.reserveGiB
    if ($requestGiB -le 0) { throw 'Invalid modpack memory reservation.' }
    Write-Host "Workbench modpack $packJson"
}
$keys = if (!$IsolatedRun) {
    foreach ($path in $Checkout) {
        $admin = git -C $path rev-parse --absolute-git-dir
        if ($LASTEXITCODE) { throw "Cannot identify checkout $path" }
        $bytes = [Text.Encoding]::UTF8.GetBytes($admin.ToLowerInvariant())
        'checkout-' + [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
    }
}
$required = @($keys | Sort-Object -Unique)
# Client is the interactive desktop. In-process actions and framebuffer captures use ScriptedClient.
if ($Kind -eq 'Client') { $required += 'client' }
if ($Modpack) { $required += 'modpack' }
function Open-Slot($name) {
    try { [IO.File]::Open((Join-Path $lockDir $name),'OpenOrCreate','ReadWrite','None') }
    catch [IO.IOException] {
        if (($_.Exception.GetBaseException().HResult -band 65535) -notin 32,33) { throw }
    }
}
$waiting = ''
$pressureTimer = [Diagnostics.Stopwatch]::new()
$resourceTimer = [Diagnostics.Stopwatch]::new()
$lockTimer = [Diagnostics.Stopwatch]::StartNew()
$checkId = [guid]::NewGuid().ToString('N')
$memoryTrace = @{
    Path = Join-Path $PSScriptRoot ".workbench/memory/$checkId.jsonl"
    Timer = $lockTimer
    Tags = @{
        id = $checkId
        kind = $Kind
        policy = 'pack-only'
        pack = if ($Modpack) { $packPlan.pack }
        requestedGiB = $requestGiB
        checkouts = @($Checkout | ForEach-Object {
            $path = [IO.Path]::TrimEndingDirectorySeparator($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($_))
            $relative = [IO.Path]::GetRelativePath((Split-Path $PSScriptRoot), $path)
            if ($relative.StartsWith('..') -or [IO.Path]::IsPathRooted($relative)) { Split-Path $path -Leaf }
            else { $relative }
        })
        packMode = $PackMode
        isolated = $IsolatedRun.IsPresent
        pid = $PID
    }
}
while ($true) {
    $pressureTimer.Stop()
    $resourceTimer.Stop()
    $held = [Collections.Generic.List[IO.FileStream]]::new()
    $reason = 'shared resource'
    try {
        foreach ($key in $required) {
            $lock = Open-Slot $key
            if (!$lock) { break }
            $held.Add($lock)
        }
        $admission = $null
        if ($held.Count -eq $required.Count) {
            $admission = Request-WorkbenchMemory $lockDir $requestGiB
            if ($admission.Wait) {
                $reason = 'memory'
                $pressureTimer.Start()
                if ($pressureTimer.Elapsed.TotalSeconds -ge $MemoryWaitSeconds) {
                    Write-WorkbenchMemoryEvent $memoryTrace 'timeout' ($admission.Snapshot + @{
                        memoryWaitMs = $pressureTimer.ElapsedMilliseconds
                        resourceWaitMs = $resourceTimer.ElapsedMilliseconds
                    })
                    throw "Workbench memory wait expired before launch ($($admission.Wait))."
                }
            }
        }
        if ($admission.Admitted) {
            if ($admission.Lease) { $held.Add($admission.Lease) }
            $workbenchLockMilliseconds = $lockTimer.ElapsedMilliseconds
            $waits = @{
                memoryWaitMs = $pressureTimer.ElapsedMilliseconds
                resourceWaitMs = $resourceTimer.ElapsedMilliseconds
            }
            Write-WorkbenchMemoryEvent $memoryTrace 'admitted' ($admission.Snapshot + $waits)
            $probe = $null
            $launcherOutcome = 'error'
            Push-Location -LiteralPath $Checkout[0]
            $previousInput = $env:MINECRAFT_PLAYTEST_INPUT
            $previousOptions = $env:JAVA_TOOL_OPTIONS
            $previousPack = $env:WORKBENCH_PACK_PLAN
            $previousHeap = $env:_JAVA_OPTIONS
            try {
                if ('Workbench.MemoryProbe' -as [type]) {
                    try {
                        $samplePath = if ($memoryTrace.Path) { [IO.Path]::ChangeExtension($memoryTrace.Path, 'csv') }
                        $probe = [Workbench.MemoryProbe]::new($samplePath)
                    } catch {
                        Write-Warning 'Workbench memory sampling unavailable for this check.' -WarningAction Continue
                    }
                }
                $PSNativeCommandUseErrorActionPreference = $true
                if ($Modpack) {
                    $env:WORKBENCH_PACK_PLAN = $packJson
                    if ($PackMode -ne 'pair') {
                        $env:_JAVA_OPTIONS = "$previousHeap -Xmx$($packPlan.heapsGiB.$PackMode)G".Trim()
                    }
                }
                if ($Kind -in 'Client','ScriptedClient') {
                    if ($RequireMouseCapture) {
                        if ($previousInput -in 'hidden','visible') { throw 'Cannot enable capture inside a protected run.' }
                        $env:MINECRAFT_PLAYTEST_INPUT = 'capture'
                    } else {
                        $mode = if ($Kind -eq 'ScriptedClient') { 'hidden' } else { 'visible' }
                        $guard = Join-Path $PSScriptRoot '.tools/mouse/mouse.jar'
                        & python -B "$PSScriptRoot/tools/playtest/mouse/build_guard.py" --check
                        if ($LASTEXITCODE) { throw 'Install the playtest mouse guard before launching.' }
                        $env:MINECRAFT_PLAYTEST_INPUT = $mode
                        # Cover direct JVM launches and snapshots of generated client launchers.
                        $env:JAVA_TOOL_OPTIONS = ($previousOptions + ' "-javaagent:' + $guard + '=' + $mode + '"').Trim()
                    }
                }
                & $Run
                $launcherOutcome = 'returned'
            } finally {
                if ($Modpack) {
                    $env:WORKBENCH_PACK_PLAN = $previousPack
                    $env:_JAVA_OPTIONS = $previousHeap
                }
                $env:JAVA_TOOL_OPTIONS = $previousOptions
                $env:MINECRAFT_PLAYTEST_INPUT = $previousInput
                Pop-Location
                $summary = @{ runMs = $lockTimer.ElapsedMilliseconds - $workbenchLockMilliseconds }
                if ($probe) {
                    $probe.Dispose()
                    $summary.samples = $probe.Samples
                    $summary.recordedSamples = $probe.Recorded
                    if ($probe.Samples) {
                        $summary.minFreeRamGiB = [math]::Round($probe.LowRam / 1GB, 3)
                        $summary.minFreeCommitGiB = [math]::Round($probe.LowCommit / 1GB, 3)
                    }
                }
                Write-WorkbenchMemoryEvent $memoryTrace $launcherOutcome ($summary + $waits)
            }
            return
        }
    } finally { foreach ($lock in $held) { $lock.Dispose() } }
    if ($waiting -ne $reason) {
        Write-WorkbenchMemoryEvent $memoryTrace 'waiting' (@{ reason = $reason } + ($admission.Snapshot ?? @{}))
        $detail = if ($reason -eq 'memory') { " ($($admission.Wait))" } else { '' }
        Write-Host "Waiting for Workbench $reason for this $Kind run$detail..."
        $waiting = $reason
    }
    if ($reason -eq 'memory') {
        Start-Sleep -Milliseconds 2000
    } else {
        $resourceTimer.Start()
        Start-Sleep -Milliseconds 500
    }
}

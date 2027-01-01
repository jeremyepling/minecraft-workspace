#Requires -Version 7
<#
.SYNOPSIS
Validate registered mod target metadata and check one integration target or the full matrix.
.PARAMETER Scope
Iterate runs only 1.21.1 NeoForge. Full (the default) checks every declared version and loader.
Both run JUnit and assemble without changing profiles. brine also checks Node. Gameplay mods compile scripted clients.
.PARAMETER Plan
Return the planned checks for the selected scope without launching Gradle.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Checkout,
    [ValidateSet('Iterate','Full')][string]$Scope = 'Full',
    [switch]$Plan,
    [switch]$Offline,
    [ValidatePattern('^[a-f0-9]{32}$')][string]$QueueId
)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path -LiteralPath $Checkout).Path
$result = & python -B "$PSScriptRoot/tools/ecosystem.py" matrix --checkout $path --scope $Scope
if ($LASTEXITCODE) { throw "Invalid target matrix in $path" }
$matrix = $result | ConvertFrom-Json
$targets = @($matrix.targets)
if (!$targets.Count) { throw "No supported targets in $path" }
$parityTasks = @($matrix.tasks)
if ($Plan) { return $parityTasks }
Write-Host "$Scope checks for $path ($($targets.Count) targets). Gameplay runs separately."
$parityTasks += '--console=plain','--continue','-PskipPlaytestSync'
if ($Offline) { $parityTasks += '--offline' }
$history = "$PSScriptRoot/tools/workbench.py"
$queueWorker = "$PSScriptRoot/tools/workbench_queue.py"
$queueArgs = @()
if ($QueueId) { $queueArgs = @('--queue-id', $QueueId) }
$counts = @{}
$outcome = 'FAIL'
$parityReceiptId = $null
try {
    $parityReceiptId = & python -B $history begin $path $Scope @targets @queueArgs
    if ($LASTEXITCODE) { throw 'Cannot start parity history' }
} catch {
    if ($QueueId) { throw }
    $parityReceiptId = $null
    Write-Warning "Workbench unavailable. $_"
}
try {
  $launcherArgs = if ($QueueId) { @{JobId = $QueueId} } else { @{} }
  & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" @launcherArgs -Kind Build -GradleTarget $targets -Checkout $path -Run {
    if ($QueueId) { & python -B $queueWorker $QueueId start $workbenchLockMilliseconds }
    $started = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    if ($matrix.adapter -eq 'pack-client') {
        $tests = Get-ChildItem packages/geometry,scripts -Filter '*.test.mjs' -File
        & node --experimental-strip-types --test $tests.FullName
        if ($LASTEXITCODE) { throw 'brine Node tests failed' }
        foreach ($target in $targets) {
            $game, $platform = $target.Split('-')
            & ./scripts/Build-PackClient.ps1 -Target $game -Loader $platform -Offline:$Offline
            if ($LASTEXITCODE) { throw "brine build failed for $target" }
        }
    } else {
        & .\gradlew.bat @parityTasks
    }
    $gradleExit = $LASTEXITCODE
    if ($parityReceiptId) {
        # Snapshot only newly written test reports under the same checkout lock.
        try {
            & python -B "$PSScriptRoot/tools/workbench_metrics.py" $parityReceiptId $started
            if ($LASTEXITCODE) { Write-Warning "JUnit history was unavailable for $parityReceiptId" }
        } catch {
            Write-Warning "JUnit history was unavailable for $parityReceiptId. $_"
        } finally { $global:LASTEXITCODE = $gradleExit }
    }
    if ($gradleExit) { throw "Target verification failed in $path" }
    & python -B "$PSScriptRoot/tools/ecosystem.py" matrix --checkout $path --scope $Scope --verify-jars
    if ($LASTEXITCODE) { throw "Mod package check failed in $path" }
    foreach ($target in $targets) {
        $build = if ($matrix.adapter -eq 'pack-client') { "pack-client/build/$target" } else { "versions/$target/build" }
        $reports = Get-ChildItem -LiteralPath "$build/test-results/test" -Filter 'TEST-*.xml'
        $total = 0
        $skipped = 0
        foreach ($report in $reports) {
            $suite = ([xml](Get-Content -LiteralPath $report.FullName -Raw)).testsuite
            if ([int]$suite.errors + [int]$suite.failures) { throw "$target failed in $($report.Name)" }
            $total += [int]$suite.tests
            $skipped += [int]$suite.skipped
        }
        if ($total -le $skipped) { throw "$target ran no JUnit cases" }
        $counts[$target] = $total - $skipped
        Write-Host "$target  JUnit $($total - $skipped) passed, $skipped skipped. Package verified."
    }
    if ($QueueId) { & python -B $queueWorker $QueueId capture }
    elseif ($parityReceiptId -and $Scope -eq 'Full' -and $matrix.adapter -ne 'pack-client') {
        & python -B $history seal-parity $parityReceiptId | Out-Null
        if ($LASTEXITCODE) { throw 'Could not archive direct Full parity artifacts' }
    }
  }
  $outcome = 'PASS'
} finally {
    if ($parityReceiptId) {
        $previousExit = $LASTEXITCODE
        try {
            & python -B $history finish $parityReceiptId $outcome ($counts | ConvertTo-Json -Compress)
            if ($LASTEXITCODE) { throw 'Cannot finish parity history' }
        } catch {
            if ($QueueId) { throw }
            Write-Warning "Workbench unavailable. $_"
        }
        finally { $global:LASTEXITCODE = $previousExit }
    }
}
if ($Scope -eq 'Iterate') {
    Write-Host 'Iteration only. Run -Scope Full and verify the changed gameplay before merging.'
} else {
    Write-Host 'Full build checks passed. Report server and client coverage separately.'
}

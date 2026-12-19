#Requires -Version 7
<#
.SYNOPSIS
Validate standalone target metadata and check one integration target or the full matrix.
.PARAMETER Scope
Iterate runs only 26.3 Fabric. Full (the default) checks every declared version and loader.
Both scopes run JUnit, assemble and compile scripted clients without changing profiles.
.PARAMETER Plan
Return just the Gradle task names for the selected scope without launching Gradle.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Checkout,
    [ValidateSet('Iterate','Full')][string]$Scope = 'Full',
    [switch]$Plan,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path -LiteralPath $Checkout).Path
$result = & python -B "$PSScriptRoot/tools/ecosystem.py" matrix --checkout $path
if ($LASTEXITCODE) { throw "Invalid target matrix in $path" }
$targets = @($result | ConvertFrom-Json)
if (!$targets.Count) { throw "No supported targets in $path" }
if ($Scope -eq 'Iterate') {
    if ('26.3-fabric' -notin $targets) { throw "Missing integration target 26.3-fabric in $path" }
    $targets = @('26.3-fabric')
}
$parityTasks = foreach ($target in $targets) {
    foreach ($task in 'test','assemble','compilePlaytestJava') { ":$($target):$task" }
}
if ($Plan) { return $parityTasks }
Write-Host "$Scope checks for $path ($($targets.Count) targets). Gameplay runs separately."
$parityTasks += '--console=plain','--continue','-PskipPlaytestSync'
if ($Offline) { $parityTasks += '--offline' }
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind Build -Checkout $path -Run {
    & .\gradlew.bat @parityTasks
    if ($LASTEXITCODE) { throw "Target verification failed in $path" }
    foreach ($target in $targets) {
        $reports = Get-ChildItem -LiteralPath "versions/$target/build/test-results/test" -Filter 'TEST-*.xml'
        $total = 0
        $skipped = 0
        foreach ($report in $reports) {
            $suite = ([xml](Get-Content -LiteralPath $report.FullName -Raw)).testsuite
            if ([int]$suite.errors + [int]$suite.failures) { throw "$target failed in $($report.Name)" }
            $total += [int]$suite.tests
            $skipped += [int]$suite.skipped
        }
        if ($total -le $skipped) { throw "$target ran no JUnit cases" }
        Write-Host "$target  JUnit $($total - $skipped) passed, $skipped skipped. Assembled and compiled scripted fixtures."
    }
}
if ($Scope -eq 'Iterate') {
    Write-Host 'Iteration only. Run -Scope Full and verify the changed gameplay before merging.'
} else {
    Write-Host 'Full build checks passed. Report server and client coverage separately.'
}

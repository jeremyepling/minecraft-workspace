#Requires -Version 7
<#
.SYNOPSIS
Validate all standalone targets, then run shared unit tests, assembly and scripted client compilation.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Checkout,
    [switch]$Plan,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path -LiteralPath $Checkout).Path
$result = & python -B "$PSScriptRoot/tools/ecosystem.py" matrix --checkout $path
if ($LASTEXITCODE) { throw "Invalid target matrix in $path" }
$targets = @($result | ConvertFrom-Json)
if (!$targets.Count) { throw "No supported targets in $path" }
$parityTasks = foreach ($target in $targets) {
    foreach ($task in 'test','assemble','compilePlaytestJava') { ":$($target):$task" }
}
if ($Plan) { return $parityTasks }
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

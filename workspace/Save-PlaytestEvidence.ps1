#Requires -Version 7

<#
.SYNOPSIS
Copies a selected playtest capture or self-contained report outside its worktree and returns the path to share.
.EXAMPLE
.\Save-PlaytestEvidence.ps1 -Mod frenchies -Scenario captain -Label passenger-first-person -Path .\guest.png
.EXAMPLE
.\Save-PlaytestEvidence.ps1 -Mod hammer -Scenario wheel -Label open -Path .\wheel.png -Target 26.3-fabric -Scene mining -Setup "Field Day spawn, 1280x720, default textures, GUI scale 2"
#>
[CmdletBinding(DefaultParameterSetName='Archive')]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]*$')][string]$Mod,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]*$')][string]$Scenario,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]*$')][string]$Label,
    [Parameter(Mandatory)][string]$Path,
    [Parameter(Mandatory,ParameterSetName='Visual')][string]$Target,
    [Parameter(Mandatory,ParameterSetName='Visual')][string]$Scene,
    [Parameter(Mandatory,ParameterSetName='Visual')][string]$Setup,
    [Parameter(ParameterSetName='Visual')][ValidatePattern('^[0-9a-f]{40}$')][string]$Revision
)

$ErrorActionPreference = 'Stop'
$source = Get-Item -LiteralPath $Path -Force
if ($source -isnot [IO.FileInfo]) { throw "Expected a single evidence file: $Path" }

$directory = Join-Path $PSScriptRoot 'evidence' $Mod $Scenario
[IO.Directory]::CreateDirectory($directory) | Out-Null
$staging = Join-Path $directory ([IO.Path]::GetRandomFileName())
try {
    [IO.File]::Copy($source.FullName, $staging)
    $hash = (Get-FileHash -LiteralPath $staging -Algorithm SHA256).Hash.ToLowerInvariant()
    $filename = '{0}-{1}{2}' -f $Label, $hash.Substring(0, 16), $source.Extension
    $destination = Join-Path $directory $filename
    try {
        [IO.File]::Move($staging, $destination)
    } catch {
        # Concurrent saves of the same capture converge on a single finished copy.
        if (![IO.File]::Exists($destination) -or (Get-FileHash -LiteralPath $destination).Hash -ne $hash) { throw }
    }
    if ($PSCmdlet.ParameterSetName -eq 'Visual') {
        $options = @()
        if ($Revision) { $options += @('--revision', $Revision) }
        $result = & python -B "$PSScriptRoot/tools/workbench.py" capture $Mod $Target "$Scenario/$filename" --label $Label --scene $Scene --setup $Setup @options
        if ($LASTEXITCODE) { throw "Capture archived at $destination but visual comparison could not complete." }
        $capture = $result | ConvertFrom-Json
        Write-Host "Workbench $($capture.id) $($capture.evaluation.status)"
        if ($capture.evaluation.status -in 'REVIEW','INCOMPATIBLE') {
            Write-Warning "Inspect $($capture.evaluation.id) in Workbench Regressions."
        }
    }
    $destination
} finally {
    if ([IO.File]::Exists($staging)) { [IO.File]::Delete($staging) }
}

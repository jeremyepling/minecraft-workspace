#Requires -Version 7

<#
.SYNOPSIS
Copies a selected playtest capture or self-contained report outside its worktree and returns the path to share.
.EXAMPLE
.\Save-PlaytestEvidence.ps1 -Mod frenchies -Scenario captain -Label passenger-first-person -Path .\guest.png
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]*$')][string]$Mod,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]*$')][string]$Scenario,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]*$')][string]$Label,
    [Parameter(Mandatory)][string]$Path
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
    $destination
} finally {
    if ([IO.File]::Exists($staging)) { [IO.File]::Delete($staging) }
}

#Requires -Version 7
<#
.SYNOPSIS
Record a revision-specific result around an existing guarded, self-checking command.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Scenario,
    [string]$Target='26.1.2',
    [ValidateSet('fabric','neoforge')][string]$Loader='neoforge',
    [Parameter(Mandatory)][scriptblock]$Run
)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
$scriptPath = "$PSScriptRoot/tools/ecosystem.py"
$options = @('--scenario',$Scenario,'--target',$Target,'--loader',$Loader)
$before = New-TemporaryFile
try {
    python -B $scriptPath snapshot @options | Set-Content -LiteralPath $before.FullName
    if ($LASTEXITCODE) { throw 'Cannot capture scenario inputs' }
    $status = 'FAIL'
    try {
        & $Run
        if ($LASTEXITCODE) { throw "Verification exited with $LASTEXITCODE" }
        $status = 'PASS'
    } finally {
        python -B $scriptPath record @options --before $before.FullName --status $status
        if ($LASTEXITCODE) { throw 'Cannot save scenario evidence' }
    }
} finally { Remove-Item -LiteralPath $before.FullName }

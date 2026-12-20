#Requires -Version 7
# One private Frenchies Field Day copy, two launches, one verified receipt.
[CmdletBinding()]
param(
    [ValidateRange(1200,72000)][int]$Ticks = 1600,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$workspace = $PSScriptRoot
$checkout = Join-Path $workspace '../frenchies/main'
$archive = Join-Path $workspace 'manual-playtests/frenchies-field-day/Base-1.21.1.zip'
& "$workspace/Invoke-MinecraftCheck.ps1" -Kind Headless -Checkout $checkout -Run {
    if ((git branch --show-current) -ne 'main' -or (git status --porcelain)) {
        throw 'Use a clean Frenchies main checkout for this recorded run.'
    }
    $revision = git rev-parse HEAD
    $digest = (Get-FileHash -LiteralPath $archive -Algorithm SHA512).Hash
    $root = 'versions/1.21.1-neoforge/.tmp/cargo-multiplayer'
    $prior = if (Test-Path -LiteralPath $root) { @(Get-ChildItem -LiteralPath $root -Directory -Name) }
    $failure = $null
    try {
        & ./scripts/test_create_restart.ps1 -Offline:$Offline -EnduranceTicks $Ticks
    } catch {
        $failure = $_
    }
    if ($failure -and !(Test-Path -LiteralPath $root)) { throw $failure }
    $created = @(Get-ChildItem -LiteralPath $root -Directory -Name | Where-Object { $_ -notin $prior })
    if ($failure -and ($created.Count -ne 1 -or !(Test-Path -LiteralPath "$root/$($created[0])/phase-2.result"))) {
        throw $failure
    }
    if ($created.Count -ne 1) { throw 'Expected one new private save directory.' }
    # A verified assertion failure exits 1. Preserve the server diagnostic after recording it.
    $PSNativeCommandUseErrorActionPreference = $false
    & python -B "$workspace/tools/workbench.py" restart $created[0] --ticks $Ticks --revision $revision --archive-sha512 $digest --host ([Environment]::MachineName)
    if ($failure) { throw $failure }
    if ($LASTEXITCODE) { throw 'Workbench could not verify a passing restart.' }
}

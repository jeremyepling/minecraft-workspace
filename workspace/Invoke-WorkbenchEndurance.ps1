#Requires -Version 7
# One private Frenchies Field Day copy, two launches, one verified receipt.
[CmdletBinding()]
param(
    [ValidateRange(1200,72000)][int]$Ticks = 1600,
    [switch]$Offline,
    [switch]$ExerciseCatchUp,
    [ValidatePattern('^(main|feature/[a-z0-9][a-z0-9.-]*)$')][string]$Branch = 'main'
)
$ErrorActionPreference = 'Stop'
$workspace = $PSScriptRoot
$checkout = Join-Path $workspace '../frenchies/main'
if ($Branch -ne 'main') {
    $registered = git -C $checkout -c core.quotePath=false worktree list --porcelain
    $path = $null
    foreach ($line in $registered) {
        if ($line.StartsWith('worktree ')) { $candidate = $line.Substring(9) }
        if ($line -ceq "branch refs/heads/$Branch") { $path = $candidate }
    }
    if (!$path) { throw "Missing Frenchies worktree for $Branch" }
    $checkout = $path
}
$archive = Join-Path $workspace 'manual-playtests/frenchies-field-day/Base-1.21.1.zip'
& "$workspace/Invoke-MinecraftCheck.ps1" -GradleTarget 1.21.1-neoforge -Kind Headless -Checkout $checkout -Run {
    if ((git branch --show-current) -cne $Branch -or (git status --porcelain)) {
        throw 'Use a clean Frenchies checkout on the requested branch.'
    }
    $revision = git rev-parse HEAD
    $digest = (Get-FileHash -LiteralPath $archive -Algorithm SHA512).Hash
    $root = 'versions/1.21.1-neoforge/.tmp/cargo-multiplayer'
    $prior = if (Test-Path -LiteralPath $root) { @(Get-ChildItem -LiteralPath $root -Directory -Name) }
    $failure = $null
    try {
        $options = @{}
        if ($ExerciseCatchUp) {
            if (!(Get-Command ./scripts/test_create_restart.ps1).Parameters.ContainsKey('ExerciseCatchUp')) {
                throw 'Choose a Frenchies revision with the catch-up control.'
            }
            $options.ExerciseCatchUp = $true
        }
        & ./scripts/test_create_restart.ps1 -Offline:$Offline -EnduranceTicks $Ticks @options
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
    & python -B "$workspace/tools/workbench.py" restart $created[0] --ticks $Ticks --revision $revision --archive-sha512 $digest --host ([Environment]::MachineName) --branch $Branch
    if ($failure) { throw $failure }
    if ($LASTEXITCODE) { throw 'Workbench could not verify a passing restart.' }
}

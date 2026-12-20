#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Build','Headless','ScriptedClient','Client')][string]$Kind,
    [Parameter(Mandatory)][string[]]$Checkout,
    [switch]$IsolatedRun,
    [switch]$RequireMouseCapture,
    [Parameter(Mandatory)][scriptblock]$Run
)
$ErrorActionPreference = 'Stop'
if ($RequireMouseCapture -and $Kind -ne 'Client') {
    throw 'Only -Kind Client can request real mouse capture.'
}
$lockDir = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot '.locks')).FullName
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
function Open-Slot($name) {
    try { [IO.File]::Open((Join-Path $lockDir $name),'OpenOrCreate','ReadWrite','None') }
    catch [IO.IOException] {
        if (($_.Exception.GetBaseException().HResult -band 65535) -notin 32,33) { throw }
    }
}
$waiting = $false
$lockTimer = [Diagnostics.Stopwatch]::StartNew()
while ($true) {
    $held = [Collections.Generic.List[IO.FileStream]]::new()
    try {
        foreach ($key in $required) {
            $lock = Open-Slot $key
            if (!$lock) { break }
            $held.Add($lock)
        }
        if ($held.Count -eq $required.Count) {
            $workbenchLockMilliseconds = $lockTimer.ElapsedMilliseconds
            Push-Location -LiteralPath $Checkout[0]
            $previousInput = $env:MINECRAFT_PLAYTEST_INPUT
            $previousOptions = $env:JAVA_TOOL_OPTIONS
            try {
                $PSNativeCommandUseErrorActionPreference = $true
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
            } finally {
                $env:JAVA_TOOL_OPTIONS = $previousOptions
                $env:MINECRAFT_PLAYTEST_INPUT = $previousInput
                Pop-Location
            }
            return
        }
    } finally { foreach ($lock in $held) { $lock.Dispose() } }
    if (!$waiting) { Write-Host "Waiting for a shared resource used by this $Kind run..."; $waiting = $true }
    Start-Sleep -Milliseconds 500
}

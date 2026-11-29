#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Build','Headless','ScriptedClient','Client')][string]$Kind,
    [Parameter(Mandatory)][string[]]$Checkout,
    [switch]$IsolatedRun,
    [Parameter(Mandatory)][scriptblock]$Run
)
$ErrorActionPreference = 'Stop'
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
while ($true) {
    $held = [Collections.Generic.List[IO.FileStream]]::new()
    try {
        foreach ($key in $required) {
            $lock = Open-Slot $key
            if (!$lock) { break }
            $held.Add($lock)
        }
        if ($held.Count -eq $required.Count) {
            Push-Location -LiteralPath $Checkout[0]
            try {
                $PSNativeCommandUseErrorActionPreference = $true
                & $Run
            } finally { Pop-Location }
            return
        }
    } finally { foreach ($lock in $held) { $lock.Dispose() } }
    if (!$waiting) { Write-Host "Waiting for a shared resource used by this $Kind run..."; $waiting = $true }
    Start-Sleep -Milliseconds 500
}

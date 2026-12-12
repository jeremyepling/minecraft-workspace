#Requires -Version 7
param(
    [string]$Target = '26.1.2',
    [ValidateSet('fabric','neoforge')][string]$Loader = 'neoforge',
    [switch]$Profiles
)
$ErrorActionPreference = 'Stop'
$options = @('health','--target',$Target,'--loader',$Loader)
if ($Profiles) {
    $folder = if ($env:PLAYTEST_PROFILES_DIR) { $env:PLAYTEST_PROFILES_DIR } else { "$env:APPDATA/ModrinthApp/profiles" }
    $options += '--profiles', $folder
}
$json = python -B "$PSScriptRoot/tools/ecosystem.py" @options
if ($LASTEXITCODE) { throw 'Health inspection failed' }
$json | ConvertFrom-Json
foreach ($p in (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects | Where-Object toolkitProperties) {
    try {
        & "$PSScriptRoot/Sync-MinecraftToolkit.ps1" -Mod $p.key | Out-Null
        [pscustomobject]@{ check="toolkit/$($p.key)"; status='PASS'; issues=@() }
    } catch {
        [pscustomobject]@{ check="toolkit/$($p.key)"; status='FAIL'; issues=@($_.Exception.Message) }
    }
}

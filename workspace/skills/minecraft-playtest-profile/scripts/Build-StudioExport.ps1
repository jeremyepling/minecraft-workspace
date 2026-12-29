#Requires -Version 7.0
param(
    [Parameter(Mandatory)][string]$Workspace,
    [Parameter(Mandatory)][string]$Checkout,
    [Parameter(Mandatory)][string]$Minecraft,
    [Parameter(Mandatory)][string]$Loader
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$version = (Get-Content -Raw -LiteralPath (Join-Path $Checkout 'pack-client/version.txt')).Trim()
if ($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid World Studio pack client version.' }
& (Join-Path $Workspace 'Invoke-MinecraftCheck.ps1') -MinecraftVersion $Minecraft -Kind Build -Checkout $Checkout -Run {
    & .\scripts\Build-PackClient.ps1 -Target $Minecraft -Loader $Loader -Version $version
}

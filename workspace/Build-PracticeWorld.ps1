#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Workspace,
    [Parameter(Mandatory)][string]$Runtime,
    [Parameter(Mandatory)][string]$Archive,
    [Parameter(Mandatory)][string]$Checkout,
    [Parameter(Mandatory)][string]$ModId,
    [Parameter(Mandatory)][string]$Target,
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][string]$Exercise,
    [Parameter(Mandatory)][string]$Jar,
    [string]$Adapter,
    [Parameter(Mandatory)][string]$Name
)
$ErrorActionPreference = 'Stop'
$game = $Target.Split('-')[0]
$builder = Join-Path $PSScriptRoot 'tools/practice_build.py'
& "$Workspace/Invoke-MinecraftCheck.ps1" -MinecraftVersion $game -Kind Headless -IsolatedRun -Checkout $Checkout -Run {
    $extra = @(if ($Adapter) { "--adapter"; $Adapter })
    & python -B $builder --runtime $Runtime --archive $Archive --target $Target --checkout $Checkout `
        --version $Version --exercise $Exercise --mod-id $ModId --jar $Jar --name $Name @extra
    if ($LASTEXITCODE) { throw 'Practice world generation failed. Check the headless server output.' }
}

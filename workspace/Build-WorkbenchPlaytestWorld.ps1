#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Runtime,
    [Parameter(Mandatory)][string]$Archive,
    [Parameter(Mandatory)][string]$Checkout,
    [Parameter(Mandatory)][string]$ModId,
    [Parameter(Mandatory)][ValidatePattern('^21\.1\.\d+$')][string]$LoaderVersion,
    [Parameter(Mandatory)][string]$Jar
)
$ErrorActionPreference = 'Stop'
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -MinecraftVersion 1.21.1 -Kind Headless -IsolatedRun -Checkout $Checkout -Run {
    & python -B "$PSScriptRoot/tools/playtest/field_day.py" $Runtime $Archive --minecraft 1.21.1 --loader neoforge `
        --neoforge-version $LoaderVersion --frenchies $Checkout --mods $ModId --replace-jar $Jar
    if ($LASTEXITCODE) { throw 'Field Day build failed. Check the private server output above.' }
}

#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory,ParameterSetName='Mod')][string]$Mod,
    [Parameter(Mandatory,ParameterSetName='Module')][string]$Module
)
$ErrorActionPreference = 'Stop'
$options = if ($Module) { '--module', $Module } else { '--mod', $Mod }
$json = python -B "$PSScriptRoot/tools/ecosystem.py" impact @options
if ($LASTEXITCODE) { throw 'Impact analysis failed' }
$json | ConvertFrom-Json

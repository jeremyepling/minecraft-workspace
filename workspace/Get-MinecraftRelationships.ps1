#Requires -Version 7
param([string]$Mod)
$ErrorActionPreference = 'Stop'
$options = @('relationships')
if ($Mod) { $options += '--mod', $Mod }
$json = python -B "$PSScriptRoot/tools/ecosystem.py" @options
if ($LASTEXITCODE) { throw 'Relationship discovery failed' }
$json | ConvertFrom-Json

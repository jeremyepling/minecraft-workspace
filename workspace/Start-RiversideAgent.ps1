#Requires -Version 7
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Result)
$ErrorActionPreference = 'Stop'
$root = if ($env:MINECRAFT_WORKSPACE) { $env:MINECRAFT_WORKSPACE } else { Split-Path $PSScriptRoot }
$program = Get-Command codex.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$codex = $program.Source
if (!$codex -or $codex -like "$env:LOCALAPPDATA\Microsoft\WindowsApps\*") {
    # Store apps can move on every update and the scheduler has a different PATH.
    $package = Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1
    if (!$package) { throw 'Install Codex for this Windows user.' }
    $codex = Join-Path $env:ProgramFiles "WindowsApps\$($package.PackageFullName)\app\resources\codex.exe"
}
$env:Path = (Split-Path $codex) + ';' + $env:Path
$OutputEncoding = [Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
$prompt = [Console]::In.ReadToEnd()
if (!$prompt.Trim()) { throw 'Missing Riverside update request.' }
$prompt | & $codex exec --approve-for-me --subagents --model gpt-6.2-sol --effort medium --skip-git-repo-check --cd $root --output-last-message $Result -
exit $LASTEXITCODE

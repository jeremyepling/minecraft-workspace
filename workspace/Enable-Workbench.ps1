#Requires -Version 7
<#
.SYNOPSIS
Initialize local Workbench history and optionally register the read-only server for this Minecraft project.
#>
[CmdletBinding()]
param([switch]$RegisterCodex)
$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'tools/workbench.py'
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
& $python -B $entry refresh
if ($LASTEXITCODE) { throw 'Cannot initialize the Workbench dashboard.' }
if (!$RegisterCodex) { return }

$root = Split-Path $PSScriptRoot -Parent
$config = Join-Path $root '.codex/config.toml'
$section = @"
[mcp_servers.minecraft_workbench]
command = '$python'
args = ['-B', '$entry', 'mcp']
"@
if ($python.Contains("'") -or $entry.Contains("'")) { throw 'A path contains an unsupported single quote.' }
if (Test-Path -LiteralPath $config) {
    $content = [IO.File]::ReadAllText($config).ReplaceLineEndings()
    if (!$content.Contains($section.ReplaceLineEndings())) {
        throw "Existing project settings preserved. Add the following section to $config manually if needed.`n$section"
    }
} else {
    [IO.Directory]::CreateDirectory((Split-Path $config -Parent)) | Out-Null
    $file = [IO.File]::Open($config, 'CreateNew', 'Write', 'None')
    try { $file.Write([Text.Encoding]::UTF8.GetBytes($section + [Environment]::NewLine)) }
    finally { $file.Dispose() }
}
Write-Host "Project MCP settings at $config"

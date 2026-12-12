#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Install', SupportsShouldProcess)]
param(
    [string]$MinecraftRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$InstallCodex,
    [string]$CodexHome,
    [Parameter(ParameterSetName = 'Check')]
    [switch]$Check,
    [Parameter(ParameterSetName = 'List')]
    [switch]$List
)

$ErrorActionPreference = 'Stop'
if ($InstallCodex -and !$CodexHome) {
    $CodexHome = if ($env:CODEX_HOME) {
        $env:CODEX_HOME
    } else {
        Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex'
    }
}

$trackedFiles = git -C $PSScriptRoot ls-files -- root-AGENTS.md workspace/
if ($LASTEXITCODE -or !$trackedFiles) {
    throw 'Could not list the tracked workspace files. Run this script from the workspace configuration checkout.'
}

$mappings = @(
    foreach ($relativePath in $trackedFiles) {
        $source = Join-Path $PSScriptRoot $relativePath
        $destinationPath = if ($relativePath -eq 'root-AGENTS.md') { 'AGENTS.md' } else { $relativePath }
        [pscustomobject]@{ Source = $source; Destination = (Join-Path $MinecraftRoot $destinationPath) }
    }
    if ($CodexHome) {
        foreach ($relativePath in $trackedFiles | Where-Object { $_ -match '^workspace/(agents|skills)/' }) {
            $codexPath = $relativePath.Substring('workspace/'.Length)
            [pscustomobject]@{
                Source = Join-Path $PSScriptRoot $relativePath
                Destination = Join-Path $CodexHome $codexPath
            }
        }
        $gradleHome = if ($env:GRADLE_USER_HOME) { $env:GRADLE_USER_HOME } else { Join-Path $env:USERPROFILE '.gradle' }
        [pscustomobject]@{
            Source = Join-Path $PSScriptRoot 'workspace/tools/playtest/mouse/playtest-input.init.gradle'
            Destination = Join-Path $gradleHome 'init.d/minecraft-playtest-input.init.gradle'
        }
        [pscustomobject]@{
            Source = Join-Path $PSScriptRoot 'workspace/tools/playtest/playtest-sync.init.gradle'
            Destination = Join-Path $gradleHome 'init.d/minecraft-playtest-sync.init.gradle'
        }
    }
)

if ($List) {
    $mappings
    return
}

# Install workspace files first so existing Codex junctions see the same bytes.
$different = @(
    foreach ($mapping in $mappings) {
        $source = $mapping.Source
        $destination = $mapping.Destination
        if ((Test-Path -LiteralPath $destination -PathType Leaf) -and
            (Get-FileHash -LiteralPath $source).Hash -eq (Get-FileHash -LiteralPath $destination).Hash) {
            continue
        }

        if ($Check) {
            $destination
        } elseif ($PSCmdlet.ShouldProcess($destination, 'Install tracked workspace file')) {
            [IO.Directory]::CreateDirectory((Split-Path -Parent $destination)) | Out-Null
            Copy-Item -LiteralPath $source -Destination $destination
        }
    }
)

if ($different.Count) {
    throw ("Installed workspace files differ from this checkout: " + ($different -join ', '))
}

if ($InstallCodex -and ($Check -or $PSCmdlet.ShouldProcess($MinecraftRoot, 'Build the scripted playtest mouse guard'))) {
    $builder = Join-Path $MinecraftRoot 'workspace/tools/playtest/mouse/build_guard.py'
    $options = @(if ($Check) { '--check' })
    & python -B $builder @options
    if ($LASTEXITCODE) { throw 'Minecraft playtest mouse guard is unavailable.' }
}

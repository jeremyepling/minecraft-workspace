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

if ($CodexHome -and $IsWindows) {
    $hooksPath = Join-Path $CodexHome 'hooks.json'
    $hookScript = Join-Path ([IO.Path]::GetFullPath($MinecraftRoot)) 'workspace/Send-ReconstructionRouting.ps1'
    $handler = [ordered]@{
        type = 'command'
        command = 'pwsh.exe -NoLogo -NoProfile -NonInteractive -File "' + $hookScript + '"'
        statusMessage = 'Loading Minecraft Reconstruction routing'
        timeout = 10
    }

    $configuration = if (Test-Path -LiteralPath $hooksPath -PathType Leaf) {
        Get-Content -LiteralPath $hooksPath -Raw | ConvertFrom-Json -AsHashtable
    } else {
        [ordered]@{}
    }
    $configuration.hooks ??= [ordered]@{}
    $promptHooks = @($configuration.hooks.UserPromptSubmit | Where-Object { $null -ne $_ })
    $managedGroup = $promptHooks | Where-Object {
        $_.hooks.Count -eq 1 -and $_.hooks[0].statusMessage -eq $handler.statusMessage
    } | Select-Object -First 1

    if (!$managedGroup -or ($managedGroup.hooks[0] | ConvertTo-Json -Compress) -ne ($handler | ConvertTo-Json -Compress)) {
        if ($Check) {
            $different += "$hooksPath (Reconstruction routing hook)"
        } elseif ($PSCmdlet.ShouldProcess($hooksPath, 'Register the Reconstruction routing hook')) {
            if ($managedGroup) {
                $managedGroup.hooks = @($handler)
            } else {
                $configuration.hooks.UserPromptSubmit = $promptHooks + @(@{ hooks = @($handler) })
            }
            [IO.Directory]::CreateDirectory((Split-Path -Parent $hooksPath)) | Out-Null
            $configuration | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $hooksPath -Encoding utf8NoBOM
        }
    }
}

if ($different.Count) {
    throw ("Installed workspace files differ from this checkout: " + ($different -join ', '))
}

#Requires -Version 7
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$MinecraftRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
$trackedFiles = git -C $PSScriptRoot ls-files -- root-AGENTS.md workspace/
if ($LASTEXITCODE -or !$trackedFiles) {
    throw 'Could not list the tracked workspace files. Run this script from the workspace configuration checkout.'
}

$different = @(
    foreach ($relativePath in $trackedFiles) {
        $source = Join-Path $PSScriptRoot $relativePath
        $destinationPath = if ($relativePath -eq 'root-AGENTS.md') { 'AGENTS.md' } else { $relativePath }
        $destination = Join-Path $MinecraftRoot $destinationPath
        if ((Test-Path -LiteralPath $destination -PathType Leaf) -and
            (Get-FileHash -LiteralPath $source).Hash -eq (Get-FileHash -LiteralPath $destination).Hash) {
            continue
        }

        if ($Check) {
            $destinationPath
        } elseif ($PSCmdlet.ShouldProcess($destination, 'Install tracked workspace file')) {
            [IO.Directory]::CreateDirectory((Split-Path -Parent $destination)) | Out-Null
            Copy-Item -LiteralPath $source -Destination $destination
        }
    }
)

if ($different.Count) {
    throw ("Installed workspace files differ from this checkout: " + ($different -join ', '))
}

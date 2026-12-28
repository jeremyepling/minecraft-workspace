#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Install', SupportsShouldProcess)]
param(
    [string]$MinecraftRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$InstallCodex,
    [string]$CodexHome,
    [string]$ReleaseTools,
    [Parameter(ParameterSetName = 'Check')]
    [switch]$Check,
    [Parameter(ParameterSetName = 'List')]
    [switch]$List
)

$ErrorActionPreference = 'Stop'
if ($ReleaseTools) {
    if ($List) { throw 'Use -ReleaseTools with Install or Check.' }
    $recovery = @{
        'mouse/asm.jar' = '6f3828a215c920059a5efa2fb55c233d6c54ec5cadca99ce1b1bdd10077c7ddd'
        'showcase/ffmpeg.exe' = 'e9fd5e711debab9d680955fc1e38a2c1160fd280b144476cc3f62bc43ef49db1'
    }
    foreach ($name in $recovery.Keys) {
        $inputFile = Join-Path $ReleaseTools (Split-Path -Leaf $name)
        $localTool = Join-Path $MinecraftRoot "workspace/.tools/$name"
        if ((Get-FileHash -LiteralPath $inputFile -Algorithm SHA256).Hash -ne $recovery[$name]) {
            throw "Recovery file differs from the recorded tool: $inputFile"
        }
        if (!(Test-Path -LiteralPath $localTool)) {
            if ($Check) { throw "Missing $localTool" }
            if (!$PSCmdlet.ShouldProcess($localTool, 'Restore verified release tool')) { continue }
            [IO.Directory]::CreateDirectory((Split-Path -Parent $localTool)) | Out-Null
            [IO.File]::Copy($inputFile, $localTool, $false)
        }
        if ((Get-FileHash -LiteralPath $localTool -Algorithm SHA256).Hash -ne $recovery[$name]) {
            throw "Different tool already present, preserved $localTool"
        }
    }
}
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

if ($InstallCodex -and ($Check -or $PSCmdlet.ShouldProcess($MinecraftRoot, 'Build the Minecraft playtest guard'))) {
    $builder = Join-Path $MinecraftRoot 'workspace/tools/playtest/mouse/build_guard.py'
    $options = @(if ($Check) { '--check' })
    $originalHome = $env:GRADLE_USER_HOME
    try {
        if ($ReleaseTools -and !$Check) {
            # Supply the pinned bootstrap jar to the existing builder without editing the shared Gradle cache.
            $env:GRADLE_USER_HOME = Join-Path $MinecraftRoot 'workspace/.tools/recovery-cache'
            $asm = Join-Path $MinecraftRoot 'workspace/.tools/mouse/asm.jar'
            $cache = Join-Path $env:GRADLE_USER_HOME 'caches/modules-2/files-2.1/org.ow2.asm/asm/9.9.1/recovery'
            [IO.Directory]::CreateDirectory($cache) | Out-Null
            $dependency = Join-Path $cache 'asm-9.9.1.jar'
            if (!(Test-Path -LiteralPath $dependency)) { [IO.File]::Copy($asm, $dependency, $false) }
        }
        & python -B $builder @options
        if ($LASTEXITCODE) { throw 'Minecraft playtest guard is unavailable.' }
    } finally {
        $env:GRADLE_USER_HOME = $originalHome
    }
}

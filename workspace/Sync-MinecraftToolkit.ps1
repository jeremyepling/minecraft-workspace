#Requires -Version 7.2
<#
.SYNOPSIS
Check consumer snapshots against their own toolkit commits, or update named checkouts.
.DESCRIPTION
Defaults to all four main checkouts. Use -Mod to select main checkouts or
-Checkout for explicit paths. -Revision overrides the pinned revision.
Only -Update writes snapshots. It requires both -Checkout and -Revision.
After a fresh build, -CheckJars also checks the private classes in each
Fabric and NeoForge target's production jar. It does not run Gradle.
.EXAMPLE
./Sync-MinecraftToolkit.ps1 -Mod hammer,builders-workshop
.EXAMPLE
./Sync-MinecraftToolkit.ps1 -Update -Checkout ../hammer/worktrees/wheel -ToolkitDir ../minecraft-toolkit/worktrees/wheel -Revision HEAD
.EXAMPLE
./Sync-MinecraftToolkit.ps1 -Checkout ../hammer/worktrees/wheel -CheckJars
#>
[CmdletBinding(DefaultParameterSetName='Main')]
param(
    [Parameter(ParameterSetName='Main')]
    [string[]]$Mod,
    [Parameter(ParameterSetName='Paths')][ValidateNotNullOrEmpty()][string[]]$Checkout,
    [string]$ToolkitDir = (Join-Path $PSScriptRoot '../minecraft-toolkit/main'),
    [ValidateNotNullOrEmpty()][string]$Revision,
    [switch]$Update,
    [switch]$CheckJars
)
$ErrorActionPreference = 'Stop'
if ($Update -and (!$Checkout -or !$Revision -or $CheckJars)) {
    throw 'Use -Update with explicit -Checkout paths and -Revision. Run -CheckJars separately after rebuilding.'
}
if (!$Checkout) {
    $consumers = (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects | Where-Object toolkitProperties
    if (!$Mod) { $Mod = $consumers.key }
    $Checkout = foreach ($name in $Mod) {
        $project = $consumers | Where-Object key -eq $name
        if (!$project) { throw "No toolkit snapshot registered for $name" }
        Join-Path $PSScriptRoot "../$($project.checkout)"
    }
}
$sync = Join-Path $ToolkitDir 'Sync-Toolkit.ps1'
if (!(Test-Path -LiteralPath $sync -PathType Leaf)) { throw "Missing $sync. Check -ToolkitDir." }
if ($Revision) {
    # Resolve moving refs once so all selected consumers receive the same snapshot.
    $commit = git -C $ToolkitDir rev-parse --verify --end-of-options "$Revision^{commit}"
    if ($LASTEXITCODE) { throw "Cannot resolve toolkit revision $Revision in $ToolkitDir" }
    $Revision = $commit
}

function Test-ToolkitJars([string]$Consumer) {
    $snapshot = Join-Path $Consumer 'gradle/toolkit'
    $pin = ConvertFrom-StringData (Get-Content -LiteralPath "$snapshot/toolkit.properties" -Raw)
    $prefix = $pin.namespace.Replace('.', '/') + '/'
    $sources = Join-Path $snapshot 'sources'
    $classes = foreach ($source in Get-ChildItem -LiteralPath $sources -File -Recurse -Filter '*.java') {
        if ($source.Name -eq 'package-info.java') { continue }
        $path = [IO.Path]::GetRelativePath($sources, $source.FullName).Replace('\','/')
        $prefix + [IO.Path]::ChangeExtension($path, 'class')
    }
    $modInfo = Get-Content -LiteralPath "$Consumer/gradle.properties" | Where-Object { $_ -match '^mod_(id|version)\s*=' }
    $properties = ConvertFrom-StringData ($modInfo -join "`n")
    $targets = Get-ChildItem -LiteralPath "$Consumer/versions" -Directory | Where-Object {
        $_.Name -match '-(fabric|neoforge)$' -and (Test-Path -LiteralPath "$($_.FullName)/gradle.properties")
    }
    if (!$targets) { throw "No Fabric or NeoForge targets in $Consumer" }
    foreach ($target in $targets) {
        $file = "$($properties.mod_id)-$($target.Name)-$($properties.mod_version).jar"
        $jar = [IO.Compression.ZipFile]::OpenRead((Join-Path $target.FullName "build/libs/$file"))
        try {
            foreach ($class in $classes) {
                if (!$jar.GetEntry($class)) { throw "$file missing $class" }
            }
            foreach ($entry in $jar.Entries) {
                if ($entry.FullName -cmatch '^net/j40climb/(?:[^/]+/internal/)?toolkit/.*\.class$' -and
                    !$entry.FullName.StartsWith($prefix, [StringComparison]::Ordinal)) {
                    throw "$file contains unexpected toolkit class $($entry.FullName)"
                }
            }
            Write-Output "Verified $file ($($pin.namespace))"
        } finally { $jar.Dispose() }
    }
}

$paths = Resolve-Path -LiteralPath $Checkout
foreach ($path in $paths) {
    if ($Update) { & $sync -Consumer $path.Path -Revision $Revision }
    & $sync -Consumer $path.Path -Revision $Revision -Check
    if ($CheckJars) { Test-ToolkitJars $path.Path }
}

#Requires -Version 7.2
<#
.SYNOPSIS
Exercise the installed workspace helpers in a disposable workspace. Pass
-ToolkitDir to a real toolkit checkout to supply its Sync-Toolkit.ps1.
#>
[CmdletBinding()]
param(
    [string]$ToolkitDir = (Join-Path $PSScriptRoot '../../minecraft-toolkit/main'),
    # Keep the Git fixture beneath a short path on Windows.
    [string]$TestRoot = $PSScriptRoot
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$temp = (Resolve-Path -LiteralPath $TestRoot).Path
$root = Join-Path $temp ('toolkit-' + [guid]::NewGuid().ToString('N'))
$main = Join-Path $root 'minecraft-toolkit/main'
$workspace = Join-Path $root 'workspace'
$sync = Join-Path $workspace 'Sync-MinecraftToolkit.ps1'

function Assert-Failure([scriptblock]$Action, [string]$Message) {
    try { & $Action | Out-Null } catch {
        if ($_.Exception.Message -like "*$Message*") { return }
        throw
    }
    throw "Expected failure containing $Message"
}

function Save-Fixture([string]$Repo) {
    git -C $Repo add .
    git -C $Repo -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm fixture
}

try {
    [void][IO.Directory]::CreateDirectory($workspace)
    foreach ($file in 'ecosystem.json','Sync-MinecraftToolkit.ps1','Get-MinecraftStatus.ps1','Feature.ps1','checkout-guide.txt') {
        Copy-Item -LiteralPath "$PSScriptRoot/../$file" -Destination $workspace
    }
    git init -q -b main $main
    Copy-Item -LiteralPath "$ToolkitDir/Sync-Toolkit.ps1" -Destination $main
    [void][IO.Directory]::CreateDirectory("$main/gradle")
    Set-Content -LiteralPath "$main/gradle/embed.gradle" -Value '// original'
    Set-Content -LiteralPath "$main/.gitignore" -Value 'AGENTS.override.md'
    $sources = "$main/modules/input/src/main/java/net/j40climb/toolkit/input"
    [void][IO.Directory]::CreateDirectory($sources)
    Set-Content -LiteralPath "$sources/Key.java" -Value 'package net.j40climb.toolkit.input; class Key {}'
    Save-Fixture $main
    $consumers = foreach ($name in 'hammer','builders-workshop','florafauna','frenchies') {
        $path = Join-Path $root "$name/main"
        [void][IO.Directory]::CreateDirectory("$path/gradle/toolkit")
        $package = $name -eq 'builders-workshop' ? 'mallet' : $name
        Set-Content -LiteralPath "$path/gradle/toolkit/toolkit.properties" -Value "namespace=net.j40climb.$package.internal.toolkit`nmodules=input"
        $path
    }
    Assert-Failure { & $sync -Update -Revision HEAD } 'explicit -Checkout'
    Assert-Failure { & $sync -Checkout $consumers -Update } 'explicit -Checkout'
    & $sync -Update -Checkout $consumers -Revision HEAD
    & "$workspace/Feature.ps1" Start minecraft-toolkit keys
    $feature = Join-Path $root 'minecraft-toolkit/worktrees/keys'
    Set-Content -LiteralPath "$feature/gradle/embed.gradle" -Value '// changed'
    Save-Fixture $feature
    $trees = @(& "$workspace/Get-MinecraftStatus.ps1" -Offline -Mod minecraft-toolkit)
    if ($trees.Count -ne 2 -or 'feature/keys' -notin $trees.Branch) { throw 'Missing registered toolkit feature' }
    Assert-Failure { & "$workspace/Feature.ps1" Retire minecraft-toolkit keys } 'Keep toolkit commits reachable'
    $hammer = $consumers[0]
    & $sync -Update -Checkout $hammer -ToolkitDir $feature -Revision HEAD
    git -C $main merge -q --ff-only feature/keys
    & "$workspace/Feature.ps1" Retire minecraft-toolkit keys
    if (@(& $sync).Count -ne 4) { throw 'Expected four individual pin checks' }
    Assert-Failure { & $sync -Mod frenchies -Revision HEAD } 'differs'
    & $sync -Mod hammer -Revision HEAD

    Set-Content -LiteralPath "$hammer/gradle.properties" -Value "mod_id=hammer`nmod_version=1"
    foreach ($target in '26.1.2-fabric','26.1.2-neoforge') {
        $dir = "$hammer/versions/$target"
        [void][IO.Directory]::CreateDirectory("$dir/build/libs")
        Set-Content -LiteralPath "$dir/gradle.properties" -Value 'minecraft_version=26.1.2'
        $file = "$dir/build/libs/hammer-$target-1.jar"
        $zip = [IO.Compression.ZipFile]::Open($file, 'Create')
        try { [void]$zip.CreateEntry('net/j40climb/hammer/internal/toolkit/input/Key.class') } finally { $zip.Dispose() }
    }
    & $sync -Checkout $hammer -CheckJars
    $zip = [IO.Compression.ZipFile]::Open($file, 'Update')
    try { [void]$zip.CreateEntry('net/j40climb/toolkit/input/Key.class') } finally { $zip.Dispose() }
    Assert-Failure { & $sync -Mod hammer -CheckJars } 'unexpected toolkit class'
    $zip = [IO.Compression.ZipFile]::Open($file, 'Update')
    try { $zip.GetEntry('net/j40climb/hammer/internal/toolkit/input/Key.class').Delete() } finally { $zip.Dispose() }
    Assert-Failure { & $sync -Mod hammer -CheckJars } 'missing net/j40climb/hammer/internal/toolkit/input/Key.class'
    Set-Content -LiteralPath "$hammer/gradle/toolkit/embed.gradle" -Value '// drift'
    Assert-Failure { & $sync } 'differs'
    if ((Get-Content -LiteralPath "$hammer/gradle/toolkit/embed.gradle") -ne '// drift') { throw 'Check overwrote files' }
    Write-Output 'Minecraft Toolkit workspace checks passed.'
} finally {
    if ((Split-Path $root -Parent) -eq $temp.TrimEnd('\','/') -and (Test-Path -LiteralPath $root)) {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}

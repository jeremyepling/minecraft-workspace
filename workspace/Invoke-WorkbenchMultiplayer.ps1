#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('hammer', 'builders-workshop', 'florafauna')][string]$Mod,
    [switch]$Offline
)

$ErrorActionPreference = 'Stop'

function Test-Jdk25([string]$Path) {
    return $Path -and (Test-Path -LiteralPath "$Path/bin/javac.exe" -PathType Leaf) -and
        (Select-String -LiteralPath "$Path/release" -Pattern '^JAVA_VERSION="25[."]' -Quiet -ErrorAction SilentlyContinue)
}

$workspace = $PSScriptRoot
$Mod = $Mod.ToLowerInvariant()
$checkout = (Resolve-Path -LiteralPath (Join-Path $workspace "../$Mod/main")).Path
$options = @()
if ($Offline) { $options += '--offline' }

$previousJava = $env:JAVA_HOME
$jdk = $previousJava
if (!(Test-Jdk25 $jdk)) {
    $jdk = $null
    foreach ($command in (Get-Command javac.exe -CommandType Application -All -ErrorAction SilentlyContinue)) {
        $candidate = Split-Path -Parent (Split-Path -Parent $command.Path)
        if (Test-Jdk25 $candidate) {
            $jdk = $candidate
            break
        }
    }
    if (!$jdk) { throw 'Set JAVA_HOME to a JDK 25 installation or put its javac.exe on PATH.' }
}

try {
    $env:JAVA_HOME = $jdk
    & "$workspace/Invoke-MinecraftCheck.ps1" -Kind Headless -Checkout $checkout -Run {
        $PSNativeCommandUseErrorActionPreference = $false
        & python -B "$workspace/tools/workbench_multiplayer.py" $Mod @options
        if ($LASTEXITCODE) { throw "Workbench multiplayer check failed for $Mod (exit $LASTEXITCODE)." }
    }
} finally {
    $env:JAVA_HOME = $previousJava
}

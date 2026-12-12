#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Mod')]
param(
    [Parameter(Mandatory, Position = 0, ParameterSetName = 'Mod')]
    [ValidateSet('hammer', 'florafauna', 'frenchies', 'wands', 'all')][string]$Mod,
    [Parameter(Mandatory, ParameterSetName = 'Checkout')][string]$Checkout,
    [ValidateSet('both', 'fabric', 'neoforge')][string]$Loader = 'both'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($Mod -eq 'all') {
    foreach ($name in 'florafauna', 'wands', 'hammer', 'frenchies') {
        & $PSCommandPath $name -Loader $Loader
    }
    return
}
if (!$Checkout) {
    $Checkout = if ($Mod -eq 'wands') { Join-Path $root 'wands/worktrees/playtest' } else { Join-Path $root "$Mod/main" }
}
$Checkout = (Resolve-Path -LiteralPath $Checkout).Path
$wandsPlaytest = $Checkout -eq [IO.Path]::GetFullPath((Join-Path $root 'wands/worktrees/playtest'))
if ($wandsPlaytest -and (git -C $Checkout branch --show-current) -ne 'playtest') {
    throw 'The Building Wands profile checkout must be on playtest.'
}
$mainMod = @('florafauna', 'hammer', 'frenchies') | Where-Object {
    $Checkout -eq [IO.Path]::GetFullPath((Join-Path $root "$_/main"))
}
if ($Loader -eq 'both' -and ($wandsPlaytest -or ($mainMod -and (git -C $Checkout branch --show-current) -eq 'main'))) {
    $previousJava = $env:JAVA_HOME
    try {
        if (!$previousJava -or !(Select-String -LiteralPath "$previousJava/release" -Pattern '^JAVA_VERSION="25[."]' -Quiet -ErrorAction SilentlyContinue)) {
            $jdk = Get-ChildItem "$env:ProgramFiles/Eclipse Adoptium/jdk-25*", "$env:ProgramFiles/Microsoft/jdk-25*" -Directory -ErrorAction SilentlyContinue |
                Where-Object { Test-Path -LiteralPath "$($_.FullName)/bin/javac.exe" } | Select-Object -First 1
            if (!$jdk) { throw 'Set JAVA_HOME to JDK 25 for the profile build.' }
            $env:JAVA_HOME = $jdk.FullName
        }
        & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind Build -Checkout $Checkout -Run {
            & .\gradlew.bat :syncMainPlaytestProfiles --console=plain
        }
    } finally {
        $env:JAVA_HOME = $previousJava
    }
    return
}
$loaders = if ($Loader -eq 'both') { 'fabric', 'neoforge' } else { $Loader }
[string[]]$tasks = foreach ($platform in $loaders) {
    $target = "26.1.2-$platform"
    if (!(Test-Path -LiteralPath "$Checkout/versions/$target/gradle.properties")) {
        if ((Test-Path -LiteralPath "$Checkout/gradle.properties") -and
            (Select-String -LiteralPath "$Checkout/gradle.properties" -Pattern '^mod_id=frenchies$' -Quiet)) {
            $target = "26.1-$platform"
        }
        if (!(Test-Path -LiteralPath "$Checkout/versions/$target/gradle.properties")) {
            throw "Missing a 26.1.2-compatible $platform target in $Checkout."
        }
    }
    ":${target}:assemble"
}
if ($Checkout.StartsWith((Join-Path $root 'wands') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    $tasks += '-PexplicitWandsPlaytest'
}
Write-Host "Building $Checkout $tasks"
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind Build -Checkout $Checkout -Run {
    & .\gradlew.bat @tasks --console=plain
}

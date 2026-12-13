#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Mod')]
param(
    [Parameter(Mandatory, Position = 0, ParameterSetName = 'Mod')]
    [string]$Mod,
    [Parameter(Mandatory, ParameterSetName = 'Checkout')][string]$Checkout,
    [ValidateSet('both', 'fabric', 'neoforge')][string]$Loader = 'both'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$enrolled = (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects | Where-Object profiles
if ($Mod -eq 'all') {
    foreach ($name in $enrolled.key) {
        & $PSCommandPath $name -Loader $Loader
    }
    return
}
if (!$Checkout) {
    $selection = $enrolled | Where-Object key -eq $Mod
    if (!$selection) { throw "Unknown profile project '$Mod'. Choose all or $($enrolled.key -join ', ')." }
    $Checkout = Join-Path $root $selection.checkout
}
$Checkout = (Resolve-Path -LiteralPath $Checkout).Path
$project = $enrolled | Where-Object { $Checkout -eq [IO.Path]::GetFullPath((Join-Path $root $_.checkout)) }
if ($project -and (git -C $Checkout branch --show-current) -ne $project.branch) {
    throw "Profile checkout $Checkout must be on $($project.branch)."
}
if ($Loader -eq 'both' -and $project) {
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
        throw "Missing the 26.1.2 $platform target in $Checkout."
    }
    ":${target}:assemble"
}
if ($project.kind -eq 'mod' -and $Loader -eq 'fabric') {
    $profiles = $env:PLAYTEST_PROFILES_DIR ?? (Join-Path $env:APPDATA 'ModrinthApp/profiles')
    if (Test-Path -LiteralPath "$profiles/26.3 Fabric/mods" -PathType Container) {
        $tasks += ':26.3-fabric:assemble'
    }
}
if ($Checkout.StartsWith((Join-Path $root 'wands') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    $tasks += '-PexplicitWandsPlaytest'
}
Write-Host "Building $Checkout $tasks"
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind Build -Checkout $Checkout -Run {
    & .\gradlew.bat @tasks --console=plain
}

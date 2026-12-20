#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Mod')]
param(
    [Parameter(Mandatory, Position = 0, ParameterSetName = 'Mod')]
    [string]$Mod,
    [Parameter(ParameterSetName = 'Mod')][ValidatePattern('^feature/[^ ]+$')][string]$MergeFrom,
    [Parameter(Mandatory, ParameterSetName = 'Checkout')][string]$Checkout,
    [ValidateSet('both', 'fabric', 'neoforge')][string]$Loader,
    [ValidateSet('26.3', '26.1.2')][string]$Target,
    [switch]$AllProfiles,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$enrolled = (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects | Where-Object profiles
if ($AllProfiles -and ($Loader -or $Target)) { throw 'Use -AllProfiles alone or specify a target and loader.' }
if ($MergeFrom -and ($Mod -eq 'all' -or $Mod -eq 'wands' -or $AllProfiles -or $Target -or $Loader)) {
    throw 'Use -MergeFrom with a single standalone mod and the default 26.3 Fabric target.'
}
if ($Mod -eq 'all') {
    $options = @{} + $PSBoundParameters
    $options.Remove('Mod')
    foreach ($name in $enrolled.key) {
        if ($name -eq 'wands' -and !$AllProfiles -and (!$Target -or $Target -eq '26.3') -and (!$Loader -or $Loader -eq 'fabric')) { continue }
        & $PSCommandPath $name @options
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
$wands = $Checkout.StartsWith((Join-Path $root 'wands') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)
if ($AllProfiles -and !$project) { throw 'Use the registered main or playtest checkout for -AllProfiles.' }
if (!$Loader) { $Loader = if ($wands) { 'both' } else { 'fabric' } }
if (!$Target) { $Target = if ($wands -or $Loader -ne 'fabric') { '26.1.2' } else { '26.3' } }
if ($Target -eq '26.3' -and ($wands -or $Loader -ne 'fabric')) { throw '26.3 handoff supports Fabric for standalone mods only.' }
[string[]]$tasks = if ($AllProfiles -or ($wands -and $project -and $Loader -eq 'both')) {
    ':syncMainPlaytestProfiles'
} else {
    $loaders = if ($Loader -eq 'both') { 'fabric', 'neoforge' } else { $Loader }
    foreach ($platform in $loaders) {
        $version = "$Target-$platform"
        if (!(Test-Path -LiteralPath "$Checkout/versions/$version/gradle.properties")) {
            throw "Missing the $version target in $Checkout."
        }
        ":${version}:assemble"
    }
    if ($wands) { '-PexplicitWandsPlaytest' }
}
Write-Host "Building $Checkout $tasks"
if ($DryRun) { return }
$previousJava = $env:JAVA_HOME
try {
    if (!$previousJava -or !(Select-String -LiteralPath "$previousJava/release" -Pattern '^JAVA_VERSION="25[."]' -Quiet -ErrorAction SilentlyContinue)) {
        $jdk = Get-ChildItem "$env:ProgramFiles/Eclipse Adoptium/jdk-25*", "$env:ProgramFiles/Microsoft/jdk-25*" -Directory -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath "$($_.FullName)/bin/javac.exe" } | Select-Object -First 1
        if (!$jdk) { throw 'Set JAVA_HOME to JDK 25 for the profile build.' }
        $env:JAVA_HOME = $jdk.FullName
    }
    if ($MergeFrom) {
        # The integration runners acquire their own checkout locks. Run before locking main.
        & "$PSScriptRoot/Invoke-WorkbenchIntegrations.ps1" -Mod $Mod -Branch $MergeFrom
    }
    & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind Build -Checkout $Checkout -Run {
        if ($MergeFrom) {
            & python -B "$PSScriptRoot/tools/versioning/bump_patch.py" --merge-local $project.repository $MergeFrom
            if ($LASTEXITCODE) { throw 'Local merge or patch failed. Inspect main before retrying.' }
        }
        & .\gradlew.bat @tasks --console=plain
    }
} finally {
    $env:JAVA_HOME = $previousJava
}

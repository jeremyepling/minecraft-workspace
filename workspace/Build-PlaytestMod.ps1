#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Mod')]
param(
    [Parameter(Mandatory, Position = 0, ParameterSetName = 'Mod')]
    [ValidateSet('hammer', 'florafauna', 'frenchies', 'wands')][string]$Mod,
    [Parameter(Mandatory, ParameterSetName = 'Checkout')][string]$Checkout,
    [ValidateSet('both', 'fabric', 'neoforge')][string]$Loader = 'both'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (!$Checkout) {
    $relative = switch ($Mod) {
        'frenchies' {
            if (Test-Path "$root/frenchies/main/docs/optional-integrations.md") { 'main' }
            else { 'worktrees/playtest-optional-integrations' }
        }
        'wands' { throw 'Choose the Building Wands branch to install with -Checkout <worktree>.' }
        default { 'worktrees/26.1' }
    }
    $Checkout = Join-Path $root "$Mod/$relative"
}
$Checkout = (Resolve-Path -LiteralPath $Checkout).Path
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
Write-Host "Building $Checkout $tasks"
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -Kind Build -Checkout $Checkout -Run {
    & .\gradlew.bat @tasks --console=plain
}

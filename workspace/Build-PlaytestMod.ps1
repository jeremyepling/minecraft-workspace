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
    [switch]$UltimateSelection,
    [switch]$RegisteredOnly,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$enrolled = (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects | Where-Object profiles
if ($RegisteredOnly -and ($Mod -ne 'brine' -or $UltimateSelection -or $Loader -or $Target -or $AllProfiles -or $MergeFrom)) {
    throw 'Use -RegisteredOnly by itself with brine.'
}
if ($UltimateSelection -and ($Mod -ne 'brine' -or $Loader -or $Target -or $AllProfiles -or $MergeFrom)) {
    throw 'Use -UltimateSelection by itself with brine.'
}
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
if ($project.kind -eq 'client' -or (!$project -and (Test-Path -LiteralPath "$Checkout/scripts/Build-PackClient.ps1" -PathType Leaf))) {
    if ($MergeFrom) { throw 'Merge the verified brine revision separately before updating its profiles.' }
    $targets = if ($RegisteredOnly) {
        # Only additional profiles for a registration change without a new build revision.
    } elseif ($UltimateSelection) {
        @{ Game = '1.21.1'; Loader = 'neoforge'; Ultimate = $true }
    } elseif ($AllProfiles) {
        @{ Game = '26.1.2'; Loader = 'fabric'; Profile = '26.1.2 Fabric' }
        @{ Game = '26.1.2'; Loader = 'neoforge'; Profile = '26.1.2 NeoForge' }
        @{ Game = '26.3'; Loader = 'fabric'; Profile = '26.3 Fabric' }
        if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'builds/playtest-profiles/26.3 NeoForge.mrpack') -PathType Leaf) {
            @{ Game = '26.3'; Loader = 'neoforge'; Export = '26.3 NeoForge' }
        }
        @{ Game = '1.21.1'; Loader = 'neoforge'; Ultimate = $true }
    } else {
        if (!$Loader) { $Loader = 'fabric' }
        if (!$Target) { $Target = if ($Loader -eq 'fabric') { '26.3' } else { '26.1.2' } }
        $loaders = if ($Loader -eq 'both') { 'fabric', 'neoforge' } else { $Loader }
        foreach ($platform in $loaders) {
            if ($Target -eq '26.3' -and $platform -eq 'neoforge') { throw 'No managed 26.3 NeoForge profile.' }
            $label = if ($platform -eq 'fabric') { 'Fabric' } else { 'NeoForge' }
            @{ Game = $Target; Loader = $platform; Profile = "$Target $label" }
        }
    }
    $profiles = if ($env:PLAYTEST_PROFILES_DIR) { $env:PLAYTEST_PROFILES_DIR } else { Join-Path $env:APPDATA 'ModrinthApp/profiles' }
    if ($AllProfiles -or $RegisteredOnly) {
        $targets = @($targets | Where-Object { $_ })
        $extra = & python -B "$PSScriptRoot/tools/playtest/brine_profiles.py" list
        if ($LASTEXITCODE) { throw 'Check the local brine profile registry.' }
        foreach ($profile in ($extra | ConvertFrom-Json)) {
            $targets += @{ Game = $profile.game; Loader = $profile.loader; Registered = $profile.key }
        }
    }
    $versionFile = Join-Path $Checkout 'pack-client/version.txt'
    $modVersion = (Get-Content -Raw -LiteralPath $versionFile).Trim()
    if ($modVersion -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid brine pack client version.' }
    $PSNativeCommandUseErrorActionPreference = $true
    $failures = @()
    foreach ($entry in $targets) {
        $game = $entry.Game
        $platform = $entry.Loader
        $destination = if ($entry.Registered) { $entry.Registered } elseif ($entry.Ultimate) { 'Ultimate Selection' } elseif ($entry.Export) { $entry.Export } else { $entry.Profile }
        Write-Host "Building brine $modVersion for $game $platform -> $destination"
        if ($DryRun) { continue }
        try {
            & "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -MinecraftVersion $game -Kind Build -Checkout $Checkout -Run {
                & .\scripts\Build-PackClient.ps1 -Target $game -Loader $platform -Version $modVersion
                $artifact = Join-Path $Checkout "pack-client/build/libs/brine-$game-$platform-$modVersion.jar"
                if ($entry.Registered) {
                    python -B "$PSScriptRoot/tools/playtest/brine_profiles.py" install $entry.Registered $artifact
                } elseif ($entry.Ultimate) {
                    python -B "$PSScriptRoot/tools/playtest/sync_ultimate_brine.py" $artifact
                } else {
                    if ($entry.Profile) {
                        python -B "$PSScriptRoot/tools/playtest/sync_jar.py" --install-brine $platform $artifact (Join-Path $profiles $entry.Profile)
                    }
                    if ($AllProfiles) {
                        $archive = Join-Path $PSScriptRoot "builds/playtest-profiles/$destination.mrpack"
                        if (Test-Path -LiteralPath $archive -PathType Leaf) {
                            python -B "$PSScriptRoot/tools/playtest/refresh_local_mods.py" --pack $archive --brine-jar $artifact `
                                --minecraft $game --loader $platform --backup-dir (Join-Path $PSScriptRoot '.tmp/pack-backups')
                        }
                    }
                }
            }
        } catch {
            $failures += "brine $destination failed. $($_.Exception.Message)"
        }
    }
    if ($failures) { throw ($failures -join [Environment]::NewLine) }
    return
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
if ($MergeFrom) {
    # The integration runners acquire their own checkout locks. Run before locking main.
    & "$PSScriptRoot/Invoke-WorkbenchIntegrations.ps1" -Mod $Mod -Branch $MergeFrom
}
& "$PSScriptRoot/Invoke-MinecraftCheck.ps1" -GradleTarget $Target -Kind Build -Checkout $Checkout -Run {
    if ($MergeFrom) {
        & python -B "$PSScriptRoot/tools/versioning/bump_patch.py" --merge-local $project.repository $MergeFrom
        if ($LASTEXITCODE) { throw 'Local merge or patch failed. Inspect main before retrying.' }
    }
    & .\gradlew.bat @tasks --console=plain
}

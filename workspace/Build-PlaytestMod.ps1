#Requires -Version 7
[CmdletBinding(DefaultParameterSetName = 'Mod')]
param(
    [Parameter(Mandatory, Position = 0, ParameterSetName = 'Mod')]
    [string]$Mod,
    [Parameter(ParameterSetName = 'Mod')][ValidatePattern('^feature/[^ ]+$')][string]$MergeFrom,
    [Parameter(Mandatory, ParameterSetName = 'Checkout')][string]$Checkout,
    [ValidateSet('both', 'fabric', 'neoforge')][string]$Loader,
    [ValidateSet('1.21.1', '26.3', '26.1.2')][string]$Target,
    [switch]$AllProfiles,
    [switch]$RegisteredOnly,
    [Parameter(ParameterSetName = 'Mod')][hashtable]$Deployment,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$requestedAt = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
$root = Split-Path -Parent $PSScriptRoot
$enrolled = (Get-Content "$PSScriptRoot/ecosystem.json" -Raw | ConvertFrom-Json).projects | Where-Object profiles
if ($Deployment -and ($Mod -ne 'brine' -or !($AllProfiles -or $RegisteredOnly) -or $Deployment.Revision -notmatch '^[0-9a-f]{40}$')) {
    throw 'Expected a pinned Brine deployment.'
}
if ($RegisteredOnly -and ($Mod -ne 'brine' -or $Loader -or $Target -or $AllProfiles -or $MergeFrom)) {
    throw 'Use -RegisteredOnly by itself with brine.'
}
if ($AllProfiles -and ($Loader -or $Target)) { throw 'Use -AllProfiles alone or specify a target and loader.' }
if ($MergeFrom -and ($Mod -eq 'all' -or $Mod -eq 'wands' -or $AllProfiles -or $Target -or $Loader)) {
    throw 'Use -MergeFrom with a single standalone mod and the default 1.21.1 NeoForge target.'
}
if ($Mod -eq 'all') {
    $options = @{} + $PSBoundParameters
    $options.Remove('Mod')
    foreach ($name in $enrolled.key) {
        if ($name -eq 'wands' -and !$AllProfiles -and ($Target -eq '26.3' -or (!$Target -and $Loader -eq 'fabric'))) { continue }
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
if ($AllProfiles -and !$project) { throw 'Use the registered main or playtest checkout for -AllProfiles.' }
if (!$project) {
    throw 'Feature Playtest requires a clean passing queue build. Use tools/workbench_playtest.py handoff with the queue ID and --ask. No shared profile was changed.'
}
if ($MergeFrom -and !$DryRun) {
    Push-Location -LiteralPath $Checkout
    try {
        $result = & python -B "$PSScriptRoot/tools/versioning/bump_patch.py" --try-merge-prose $project.repository $MergeFrom
        if ($LASTEXITCODE) { throw "Could not verify the merge scope for $MergeFrom" }
        if ($result -contains 'PROSE_MERGED') {
            $result | Where-Object { $_ -ne 'PROSE_MERGED' } | Write-Host
            Write-Host 'Merged prose only. No build, patch or profile change.'
            return
        }
    } finally { Pop-Location }
}
# Match Riverside's version in an independent Modrinth instance. Never resolve by game version alone.
if (!$AllProfiles -and !$RegisteredOnly) {
    if (!$Target) { $Target = if ($Loader -eq 'fabric') { '26.3' } elseif ($Loader -eq 'both') { '26.1.2' } else { '1.21.1' } }
    if (!$Loader) { $Loader = if ($Target -eq '1.21.1') { 'neoforge' } else { 'fabric' } }
    if ($Target -eq '1.21.1' -and $Loader -ne 'neoforge') { throw 'The managed 1.21.1 playtest profile uses NeoForge.' }
}
function Update-IntegrationPreview {
    $PSNativeCommandUseErrorActionPreference = $false
    & python -B "$PSScriptRoot/tools/workbench_integration_preview.py" --apply --mod $project.key
    if ($LASTEXITCODE -eq 75) {
        Write-Warning 'Integration Preview deferred. Scheduled upkeep retries after publication and when the game is idle.'
    } elseif ($LASTEXITCODE) { throw 'Integration Preview check failed.' }
}
if ($project.kind -eq 'client' -and $MergeFrom) {
    if ($DryRun) { Write-Host "Verify Brine Full handoff and merge $MergeFrom"; return }
    Push-Location $Checkout
    try {
        & python -B "$PSScriptRoot/tools/versioning/bump_patch.py" --merge-local $project.repository $MergeFrom
        if ($LASTEXITCODE) { throw 'Brine merge failed.' }
        & python -B "$PSScriptRoot/tools/brine_release.py" check (git rev-parse HEAD)
        if ($LASTEXITCODE) { throw 'Brine main verification failed. Do not push.' }
        Write-Host 'Push verified main. Sync-Brine will update the companion, Integration Preview and other enrolled packs.'
    } finally { Pop-Location }
    return
}
if ($project.kind -eq 'client' -and $Target -eq '1.21.1') {
    if ($DryRun) { Write-Host 'Verify published Brine deployment -> Integration Preview' }
    else { Update-IntegrationPreview }
    return
}
if ($project.kind -eq 'client') {
    $targets = if ($RegisteredOnly) {
        # Only additional profiles for a registration change without a new build revision.
    } elseif ($AllProfiles) {
        @{ Game = '26.1.2'; Loader = 'fabric'; Profile = '26.1.2 Fabric' }
        @{ Game = '26.1.2'; Loader = 'neoforge'; Profile = '26.1.2 NeoForge' }
        @{ Game = '26.3'; Loader = 'fabric'; Profile = '26.3 Fabric' }
        if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'builds/playtest-profiles/26.3 NeoForge.mrpack') -PathType Leaf) {
            @{ Game = '26.3'; Loader = 'neoforge'; Export = '26.3 NeoForge' }
        }
    } else {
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
            if ($profile.hostOnly) { continue }
            $targets += @{ Game = $profile.game; Loader = $profile.loader; Registered = $profile.key; Path = $profile.path }
        }
    }
    $versionFile = Join-Path $Checkout 'pack-client/version.txt'
    $modVersion = (Get-Content -Raw -LiteralPath $versionFile).Trim()
    if ($modVersion -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid brine pack client version.' }
    $PSNativeCommandUseErrorActionPreference = $true
    $bridge = Join-Path $PSScriptRoot 'tools/playtest'
    function Assert-BrineSource {
        if ((git -C $Checkout rev-parse HEAD) -ne $Deployment.Revision -or
            (git -C $Checkout status --porcelain -- pack-client scripts ':!scripts/Start-Chat.ps1')) {
            throw 'Brine sources changed during deployment. Retry with clean published main.'
        }
    }
    function Install-BrineTarget($artifact) {
        $path = if ($entry.Registered) { $entry.Path } elseif ($entry.Profile) { Join-Path $profiles $entry.Profile }
        if ($path) {
            $name = Split-Path $artifact -Leaf
            $file = Join-Path $path "mods/$name"
            $receipt = Join-Path $path '.playtest-builds/brine.sha512'
            # Skip successful destinations on scheduled retries. A pending file must
            # still be reconciled, including after a superseding revision.
            $ready = $Deployment -and (Test-Path -LiteralPath $file -PathType Leaf) -and
                (Test-Path -LiteralPath $receipt -PathType Leaf) -and
                !(Test-Path -LiteralPath "$path/.playtest-builds/brine.pending.jar") -and
                ([IO.File]::ReadAllText($receipt).Trim() -eq $checksum) -and
                ((Get-FileHash -LiteralPath $file -Algorithm SHA512).Hash -eq $checksum)
            if (!$ready) {
                $installArgs = if ($entry.Registered) {
                    "$bridge/brine_profiles.py", 'install', $entry.Registered, $artifact
                } else {
                    "$bridge/sync_jar.py", '--install-brine', $platform, $artifact, $path
                }
                $PSNativeCommandUseErrorActionPreference = $false
                python -B @installArgs
                $status = $LASTEXITCODE
                $PSNativeCommandUseErrorActionPreference = $true
                if ($status -eq 75 -and $Deployment) {
                    $Deployment.Pending.Add($destination)
                } elseif ($status) {
                    throw "Installation failed for $destination ($status)"
                }
            } else { Write-Output "Already verified: $file" }
        }
        if ($AllProfiles -and !$entry.Registered) {
            $archive = Join-Path $PSScriptRoot "builds/playtest-profiles/$destination.mrpack"
            if (Test-Path -LiteralPath $archive -PathType Leaf) {
                $receipt = "$artifact.export.sha512"
                if ($Deployment -and (Test-Path -LiteralPath $receipt -PathType Leaf) -and
                    [IO.File]::ReadAllText($receipt) -eq "$checksum $((Get-FileHash -LiteralPath $archive -Algorithm SHA512).Hash)") {
                    return
                }
                python -B "$bridge/refresh_local_mods.py" --pack $archive --brine-jar $artifact `
                    --minecraft $game --loader $platform --backup-dir (Join-Path $PSScriptRoot '.tmp/pack-backups')
                if ($Deployment) {
                    [IO.File]::WriteAllText($receipt, "$checksum $((Get-FileHash -LiteralPath $archive -Algorithm SHA512).Hash)")
                }
            }
        }
    }
    $manual = !$Deployment
    if ($manual -and !$DryRun) {
        $head = git -C $Checkout rev-parse HEAD
        $proof = & python -B "$PSScriptRoot/tools/brine_release.py" active $head
        if ($LASTEXITCODE -or !$proof) { throw 'Run Sync-Brine on verified published main before packaging.' }
        $Deployment = @{Revision=$head; Verified=(($proof | Select-Object -Last 1) | ConvertFrom-Json -AsHashtable); Pending=[Collections.Generic.List[string]]::new()}
    }
    $failures = @()
    foreach ($entry in $targets) {
        $game = $entry.Game
        $platform = $entry.Loader
        $destination = if ($entry.Registered) { $entry.Registered } elseif ($entry.Export) { $entry.Export } else { $entry.Profile }
        if ($DryRun) { Write-Host "Building brine $modVersion for $game $platform -> $destination"; continue }
        $name = "brine-$game-$platform-$modVersion.jar"
        try {
            # Sync-Brine stages immutable Full job bytes before resolving any profile.
            Assert-BrineSource
            $artifact = Join-Path $Checkout "local/pack-deploy/$($Deployment.Revision)/artifacts/$name"
            $checksum = $Deployment.Verified[$name]
            if (!$checksum -or (Get-FileHash -LiteralPath $artifact -Algorithm SHA512).Hash -ne $Deployment.Verified[$name]) {
                throw "Missing or changed Full Brine artifact $name"
            }
            Install-BrineTarget $artifact
        } catch {
            $failures += "brine $destination failed. $($_.Exception.Message)"
        }
    }
    if ($manual -and $Deployment.Pending.Count) { throw "Brine profiles busy. Scheduled sync will retry." }
    if ($failures) { throw ($failures -join [Environment]::NewLine) }
    return
}
$wands = $Checkout.StartsWith((Join-Path $root 'wands') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)
if ($AllProfiles) { $Target = '1.21.1' }
if ($Target -eq '26.3' -and ($wands -or $Loader -ne 'fabric')) { throw '26.3 handoff supports Fabric for standalone mods only.' }
[string[]]$tasks = if ($AllProfiles) {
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
    if ($wands) { '-PexplicitWandsPlaytest'; '--configure-on-demand' }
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
    & .\gradlew.bat @tasks "-PplaytestRequestedAt=$requestedAt" --console=plain
    if ($LASTEXITCODE) { throw 'Playtest build failed.' }
}
# Verification takes its own checkout lock. Release Gradle's lock first.
if ($Target -eq '1.21.1') { Update-IntegrationPreview }

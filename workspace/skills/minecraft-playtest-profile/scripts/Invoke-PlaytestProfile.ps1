#Requires -Version 7.0
[CmdletBinding()]
param(
    [switch]$RequireMouseCapture,
    [Parameter(Mandatory)][ValidateSet('ApplyPreferences', 'Prepare', 'SaveSettings', 'CheckVersions', 'Launch', 'Refresh')][string]$Action,
    [ValidateSet('1.21.1', '1.21.11', '26.1.2', '26.3')][string]$MinecraftVersion,
    [ValidateSet('fabric','neoforge')][string]$Loader = 'neoforge',
    [string]$GameDir,
    [string]$Save,
    [string]$FrenchiesDir,
    [Alias('WorldStudioDir')][string]$BrineDir,
    [switch]$RestoreSettings,
    [string]$CoreDir,
    [string]$HammerDir,
    [string]$PackVersion,
    [string]$OutputDir,
    [string]$InstalledProfile,
    [string]$PreviousPack,
    [switch]$SkipBuild,
    [switch]$ChangesOnly,
    [Alias('WorkshopDir')][string]$BuildersWorkshopDir
)

$ErrorActionPreference = 'Stop'
if (!$MinecraftVersion) {
    $MinecraftVersion = if ($Action -in 'CheckVersions', 'Refresh') { '26.1.2' } else { '26.3' }
}
$workspace = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
$root = Split-Path $workspace -Parent

function Assert-ProfileClosed([string]$Directory) {
    $profilePaths = @($Directory)
    for ($ancestor = Get-Item -LiteralPath $Directory; $ancestor; $ancestor = $ancestor.Parent) {
        if ($ancestor.LinkType -in 'Junction', 'SymbolicLink') {
            $target = $ancestor.ResolveLinkTarget($true)
            $relative = [IO.Path]::GetRelativePath($ancestor.FullName, $Directory)
            $profilePaths += [IO.Path]::GetFullPath($relative, $target.FullName)
            break
        }
    }
    $active = Get-CimInstance Win32_Process -Filter "Name='java.exe' OR Name='javaw.exe'" |
        Where-Object {
            $commandLine = $_.CommandLine
            $commandLine -and ($profilePaths | Where-Object { $commandLine.Contains($_, [StringComparison]::OrdinalIgnoreCase) })
        }
    if ($active) { throw "Close the running playtest instance before updating $Directory." }
}

function Set-ClientPreferences([string]$Directory) {
    $options = Join-Path $Directory 'options.txt'
    if (!(Test-Path -LiteralPath $options -PathType Leaf)) { throw "No saved client options at $Directory." }
    python -B (Join-Path $workspace 'tools/playtest/client_settings.py') $options $MinecraftVersion $Loader
    if ($LASTEXITCODE) { throw "Failed to apply client preferences to $Directory." }
}

if ($Action -eq 'ApplyPreferences') {
    if (!$GameDir -or !$PSBoundParameters.ContainsKey('MinecraftVersion') -or !$PSBoundParameters.ContainsKey('Loader')) {
        throw 'Specify -GameDir, -MinecraftVersion and -Loader for ApplyPreferences.'
    }
    $GameDir = (Resolve-Path -LiteralPath $GameDir).Path
    Assert-ProfileClosed $GameDir
    Set-ClientPreferences $GameDir
    return
}
if ($MinecraftVersion -eq '1.21.1') { throw '1.21.1 only supports ApplyPreferences.' }
$usesSavedSettings = $MinecraftVersion -eq '26.3'
$manifestFile = if ($usesSavedSettings) { 'addons.json' } else { "addons-$MinecraftVersion.json" }
if ($Loader -eq 'fabric') {
    if ($Action -ne 'CheckVersions' -or $MinecraftVersion -ne '26.1.2') {
        throw 'Use CheckVersions for the 26.1.2 Fabric pins or Invoke-FabricPlaytestProfile.ps1 to export.'
    }
    $manifestFile = 'addons-26.1.2-fabric.json'
}
$manifestPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "../$manifestFile")).Path
$manifest = Get-Content -Raw -LiteralPath $manifestPath | ConvertFrom-Json
& python -B "$workspace/tools/ecosystem.py" profile --manifest $manifestPath
if ($LASTEXITCODE) { throw "Unsupported integration in $manifestPath" }
$minecraft = $manifest.minecraft
$loader = $manifest.loader
if ($minecraft -ne $MinecraftVersion) { throw "Manifest $manifestPath has the wrong Minecraft version." }
if (!$usesSavedSettings) {
    if ($Action -in 'Launch', 'SaveSettings' -or $RestoreSettings -or ($MinecraftVersion -eq '1.21.11' -and $InstalledProfile)) {
        throw 'The historical profile supports export only. Launch and settings snapshots require 26.3.'
    }
    if ($Action -eq 'Prepare' -and !$GameDir) { throw 'Specify -GameDir when preparing this Minecraft version.' }
}
$profile = Join-Path $workspace ".tmp/playtest-profiles/$minecraft-$loader"
$snapshot = Join-Path $profile 'settings'
$cache = Join-Path $profile 'downloads'
if (!$GameDir -and $Action -in 'Launch', 'Prepare', 'SaveSettings') {
    $registry = Get-Content -Raw -LiteralPath (Join-Path $workspace 'ecosystem.json') | ConvertFrom-Json
    $mods = $registry.projects | Where-Object kind -eq 'mod'
    $companions = @($mods.key | Where-Object { $_ -ne 'florafauna' } | Sort-Object)
    if (!$CoreDir) { $CoreDir = Join-Path $root ($mods | Where-Object key -eq 'florafauna').checkout }
    $worktree = Split-Path -Leaf ([IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($CoreDir)))
    $GameDir = Join-Path $CoreDir "versions/26.3-neoforge/run/client-$worktree-$($companions -join '-')"
}
if ($GameDir) { $GameDir = [IO.Path]::GetFullPath($GameDir) }
$addons = $manifest.modrinth
$wandName = $manifest.local.filename
$wandPath = if ($manifest.local) { Join-Path $workspace $manifest.local.path }
$wandSha = $manifest.local.sha256
$headers = @{ 'User-Agent' = 'Minecraft-Playtest-Profile/1.0' }
$configPatterns = @(
    'config/iris.properties', 'config/sodium-options.json', 'config/lithium.properties', 'config/lambdynlights.toml',
    'config/MouseTweaks.cfg', 'config/inventoryessentials-local.toml', 'config/naturescompass-client.toml',
    'config/naturescompass-local.toml', 'config/sound_physics_remastered/*.properties',
    'config/xaerominimap*.txt', 'config/xaeroworldmap*.txt',
    'config/xaero/*/client.cfg', 'config/xaero/*/profiles/*.cfg',
    'config/jei/client/default/*.ini', 'config/mezz_config/client/default/settings.ini',
    'config/serilum/villagernames.json', 'config/serilum/villagernames/customnames.txt',
    'config/wands*.json*', 'config/frenchies.properties', 'config/neoforge-client.toml'
)

if ($Action -eq 'Refresh') {
    if (!$PackVersion) { throw 'Specify -PackVersion for the refreshed exports.' }
    $historical = $minecraft -eq '1.21.11'
    if ($historical) {
        if ($HammerDir -or $FrenchiesDir -or $BuildersWorkshopDir -or $BrineDir) { throw 'The 1.21.11 export uses only the historical FloraFauna checkout.' }
        if (!$CoreDir) { $CoreDir = Join-Path $workspace 'builds/playtest-profiles/florafauna-1.21.11' }
        if (!(Test-Path -LiteralPath $CoreDir -PathType Container)) {
            throw 'Create the historical FloraFauna checkout described in the skill, or pass its path with -CoreDir.'
        }
        $checkouts = @{ core = (Resolve-Path -LiteralPath $CoreDir).Path }
    } else {
        $checkouts = & (Join-Path $PSScriptRoot 'Get-ProfileCheckouts.ps1') $workspace $PSBoundParameters -RequireIntegrations:([bool]$manifest.bundledMods)
    }
    if (!$OutputDir) { $OutputDir = Join-Path $workspace 'builds/playtest-profiles' }
    $buildTask = if ($historical) { ':jar' } else { ":$minecraft-${loader}:jar" }
    $PSNativeCommandUseErrorActionPreference = $true
    if ($InstalledProfile) {
        $InstalledProfile = (Resolve-Path -LiteralPath $InstalledProfile).Path
        Assert-ProfileClosed $InstalledProfile
    }
    if ($PreviousPack -and !$InstalledProfile) { throw '-PreviousPack requires -InstalledProfile.' }
    $arguments = @('-B', (Join-Path $PSScriptRoot 'export_mrpack.py'), $OutputDir, '--refresh',
        '--manifest', $manifestPath, '--pack-version', $PackVersion)
    foreach ($key in $checkouts.Keys) {
        $checkout = $checkouts[$key]
        $arguments += "--$key-dir", $checkout
        $revision = git -C $checkout rev-parse --short HEAD
        if (!$SkipBuild) {
            $statusPaths = if ($historical) { '.', ':(exclude).gradle-build-cache' } else { '.' }
            if (git -C $checkout status --porcelain -- @statusPaths) {
                throw "Local source edits in $checkout. Use a clean checkout or pass -SkipBuild for prebuilt jars."
            }
        }
        Write-Host "Source $revision $checkout"
        if (!$SkipBuild) {
            if ($key -eq 'brine') {
                & (Join-Path $PSScriptRoot 'Build-BrineExport.ps1') $workspace $checkout $minecraft $loader
                continue
            }
            $dataTask = if ($key -eq 'core') { $buildTask -replace ':jar$', ':runData' }
            & (Join-Path $workspace 'Invoke-MinecraftCheck.ps1') -Kind Build -Checkout $checkout -Run {
                # A second Gradle invocation picks up FloraFauna's generated resource files.
                if ($dataTask) { & .\gradlew.bat --console=plain --quiet -PskipPlaytestSync $dataTask }
                & .\gradlew.bat --console=plain --quiet -PskipPlaytestSync $buildTask
            }
            Write-Host "Built $buildTask for $checkout"
        }
    }
    # Stage and verify pinned downloads without editing the developer or installed game directories.
    $staging = Join-Path $profile ('refresh-' + [guid]::NewGuid().ToString('N'))
    try {
        & $PSCommandPath -Action Prepare -MinecraftVersion $minecraft -GameDir $staging 6>$null
        if ($InstalledProfile) { $arguments += '--installed-profile', $InstalledProfile }
        if ($PreviousPack) { $arguments += '--previous-pack', (Resolve-Path -LiteralPath $PreviousPack).Path }
        python @arguments
        if ($InstalledProfile -and (Test-Path -LiteralPath (Join-Path $InstalledProfile 'options.txt'))) {
            Set-ClientPreferences $InstalledProfile
        }
    } finally {
        if (Test-Path -LiteralPath $staging) {
            $resolved = (Resolve-Path -LiteralPath $staging).Path
            if ([IO.Path]::GetDirectoryName($resolved) -eq $profile) {
                Remove-Item -LiteralPath $resolved -Recurse -Force
            }
        }
    }
    return
}

if ($Action -eq 'Launch') {
    if ($PSBoundParameters.ContainsKey('GameDir')) {
        throw 'Launch uses the standard 26.3 NeoForge game directory. Use Prepare for other game directories.'
    }
    if ($Save) {
        if ([IO.Path]::GetFileName($Save) -ne $Save -or $Save -in '.', '..' -or
            !(Test-Path -LiteralPath (Join-Path $GameDir "saves/$Save/level.dat") -PathType Leaf)) {
            throw "No existing world folder named '$Save' in the development client."
        }
    } else {
        $Save = 'menu-only-' + [guid]::NewGuid().ToString('N')
    }
    $checkouts = & (Join-Path $PSScriptRoot 'Get-ProfileCheckouts.ps1') $workspace $PSBoundParameters -RequireIntegrations:([bool]$manifest.bundledMods) -Development
    $sources = @($checkouts.core)
    $properties = foreach ($companion in $companions) {
        $sources += $checkouts[$companion]
        "-P${companion}Dir=$($checkouts[$companion])"
    }
    $launcher = Join-Path $workspace 'Invoke-MinecraftCheck.ps1'
    $profileScript = $PSCommandPath
    & $launcher -Kind Client -RequireMouseCapture:$RequireMouseCapture -Checkout $sources -Run {
        & $profileScript -Action Prepare -GameDir $GameDir -RestoreSettings:$RestoreSettings
        & .\gradlew.bat '-PdevMods=all' @properties "-PdevSave=$Save" ":$minecraft-${loader}:runClient"
    }
    exit $LASTEXITCODE
}

function Get-SettingsFiles([string]$Directory) {
    Get-Item -LiteralPath (Join-Path $Directory 'options.txt') -ErrorAction SilentlyContinue
    foreach ($pattern in $configPatterns + 'shaderpacks/ComplementaryReimagined*.zip.txt') {
        Get-ChildItem -Path (Join-Path $Directory $pattern) -File -ErrorAction SilentlyContinue
    }
}

function Copy-Settings([string]$From, [string]$To, [bool]$Replace) {
    foreach ($file in Get-SettingsFiles $From | Sort-Object FullName -Unique) {
        $relative = [IO.Path]::GetRelativePath($From, $file.FullName)
        $target = Join-Path $To $relative
        if ($Replace -or !(Test-Path -LiteralPath $target)) {
            [IO.Directory]::CreateDirectory((Split-Path $target -Parent)) | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $target -Force
            Write-Host "Saved $relative"
        }
    }
}

if ($Action -eq 'SaveSettings') {
    if (!(Test-Path -LiteralPath (Join-Path $GameDir 'options.txt') -PathType Leaf)) {
        throw "No saved Minecraft client options at $GameDir."
    }
    Copy-Settings $GameDir $snapshot $true
    Set-ClientPreferences $snapshot
    Write-Host "Settings snapshot: $snapshot"
    return
}

if ($Action -eq 'CheckVersions') {
    $gameQuery = [uri]::EscapeDataString('["' + $minecraft + '"]')
    foreach ($addon in $addons) {
        $project = Invoke-RestMethod -Uri "https://api.modrinth.com/v2/project/$($addon.Project)" -Headers $headers -TimeoutSec 30
        $releases = Invoke-RestMethod -Uri "https://api.modrinth.com/v2/project/$($addon.Project)/version?game_versions=$gameQuery" -Headers $headers -TimeoutSec 30
        $compatible = $releases | Where-Object { $addon.Folder -eq 'shaderpacks' -or $_.loaders -contains $loader }
        $candidate = $compatible | Where-Object version_type -eq 'release' | Select-Object -First 1
        if (!$candidate) { $candidate = $compatible | Select-Object -First 1 }
        if ($ChangesOnly -and ($candidate.id -eq $addon.versionId -or $candidate.id -in $addon.reviewedCandidates)) { continue }
        [pscustomobject]@{
            Project = $addon.Project
            Capability = $project.description
            PinnedVersion = $addon.version
            PinnedVersionId = $addon.versionId
            LatestRelease = $candidate.version_number
            LatestVersionId = $candidate.id
            ReleaseChannel = $candidate.version_type
            RequiredDependencies = ($candidate.dependencies | Where-Object dependency_type -eq 'required' | ForEach-Object { $_.version_id ?? $_.project_id }) -join ', '
        }
    }
    if ($ChangesOnly -or !$manifest.local) { return }
    [pscustomobject]@{
        Project = 'Building Wands'
        Capability = 'Extend and shape block placements with building wands.'
        PinnedVersion = $manifest.local.version
        PinnedVersionId = $wandName
        LatestRelease = 'Check the CurseForge release listing'
        LatestVersionId = ''
        ReleaseChannel = 'release'
        RequiredDependencies = 'Cloth Config'
    }
    return
}

$resources = @()
$iris = $addons | Where-Object project -eq 'iris'
$irisReady = $iris -and !$iris.disabledReason -and @($iris.requires | Where-Object { $_ -notin $addons.versionId }).Count -eq 0
if (!$irisReady) {
    $irisNote = $iris.disabledReason ?? 'The profile has no compatible Iris dependency pin.'
    Write-Warning "Iris is disabled. $irisNote"
}
foreach ($addon in @($addons) + @($manifest.bundledMods | Where-Object { $_ })) {
    foreach ($dependency in $addon.requires) {
        if ($dependency -notin $addons.versionId -and $addon.Project -ne 'iris') {
            throw "Unpinned required dependency $dependency for $($addon.Project)."
        }
    }
    $file = $addon
    $folder = $file.folder ?? 'mods'
    $hostName = if ($file.folder) { 'cdn.modrinth.com' } else { 'mediafilez.forgecdn.net' }
    if ([IO.Path]::GetFileName($file.filename) -ne $file.filename -or $folder -notin 'mods','shaderpacks' -or
        $file.sha512 -notmatch '^[a-f0-9]{128}$' -or ([uri]$file.url).Scheme -ne 'https' -or ([uri]$file.url).Host -ne $hostName) {
        throw "Unexpected file metadata for $($addon.Project)."
    }
    $local = Join-Path $cache $file.filename
    if (!(Test-Path -LiteralPath $local -PathType Leaf)) {
        [IO.Directory]::CreateDirectory($cache) | Out-Null
        $temporary = Join-Path $cache ([guid]::NewGuid().ToString('N') + '.download')
        try {
            Invoke-WebRequest -Uri $file.url -Headers $headers -OutFile $temporary -TimeoutSec 90
            if ((Get-FileHash -LiteralPath $temporary -Algorithm SHA512).Hash -ne $file.sha512) {
                throw "Hash mismatch for $($file.filename)."
            }
            Move-Item -LiteralPath $temporary -Destination $local
        } finally {
            if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
        }
    }
    if ((Get-FileHash -LiteralPath $local -Algorithm SHA512).Hash -ne $file.sha512) {
        throw "Hash mismatch for cached $($file.filename)."
    }
    if ($addon.disabledReason -or ($addon.Project -eq 'iris' -and !$irisReady)) { $folder = '.playtest-disabled-mods' }
    $resources += @{ From = $local; To = Join-Path $GameDir (Join-Path $folder $file.filename) }
    if ($addon.Project -eq 'iris') {
        $otherFolder = if ($irisReady) { '.playtest-disabled-mods' } else { 'mods' }
        $irisOther = Join-Path $GameDir (Join-Path $otherFolder $file.filename)
        $irisHash = $file.sha512
    }
}
if ($manifest.local.requires -notin $addons.versionId) {
    throw 'Cloth Config must be pinned for Building Wands.'
}
if (!(Test-Path -LiteralPath $wandPath -PathType Leaf)) {
    [IO.Directory]::CreateDirectory((Split-Path $wandPath -Parent)) | Out-Null
    $temporary = "$wandPath.$([guid]::NewGuid().ToString('N')).download"
    try {
        Invoke-WebRequest -Uri $manifest.local.url -Headers $headers -OutFile $temporary -TimeoutSec 90
        if ((Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash -ne $wandSha) {
            throw "Hash mismatch for Building Wands."
        }
        Move-Item -LiteralPath $temporary -Destination $wandPath
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
    }
}
if ((Get-FileHash -LiteralPath $wandPath -Algorithm SHA256).Hash -ne $wandSha) {
    throw "Hash mismatch for Building Wands at $wandPath."
}
$resources += @{ From = $wandPath; To = Join-Path $GameDir "mods/$wandName" }

foreach ($file in $resources) {
    if ((Test-Path -LiteralPath $file.To) -and
        ((Get-FileHash -LiteralPath $file.From).Hash -ne (Get-FileHash -LiteralPath $file.To).Hash)) {
        throw "Different file already present at $($file.To)."
    }
}
if ($irisOther -and (Test-Path -LiteralPath $irisOther -PathType Leaf)) {
    if ((Get-FileHash -LiteralPath $irisOther -Algorithm SHA512).Hash -ne $irisHash) {
        throw "Different Iris file already present at $irisOther."
    }
}
$disabledMods = @($addons | Where-Object { $_.folder -eq 'mods' -and $_.disabledReason -and $_.project -ne 'iris' })
$retiredMods = foreach ($retired in @($manifest.parkedMods | Where-Object { $_ }) + $disabledMods) {
    if ([IO.Path]::GetFileName($retired.filename) -ne $retired.filename -or $retired.sha512 -notmatch '^[a-f0-9]{128}$') {
        throw 'Unexpected parked mod metadata.'
    }
    $active = Join-Path $GameDir "mods/$($retired.filename)"
    $parked = Join-Path $GameDir ".playtest-disabled-mods/$($retired.filename)"
    foreach ($path in $active, $parked) {
        if ((Test-Path -LiteralPath $path -PathType Leaf) -and
            (Get-FileHash -LiteralPath $path -Algorithm SHA512).Hash -ne $retired.sha512) {
            throw "Different mod already present at $path."
        }
    }
    if (Test-Path -LiteralPath $active -PathType Leaf) {
        @{ Active = $active; Parked = $parked }
    }
}
foreach ($file in $resources) {
    [IO.Directory]::CreateDirectory((Split-Path $file.To -Parent)) | Out-Null
    if (!(Test-Path -LiteralPath $file.To)) { Copy-Item -LiteralPath $file.From -Destination $file.To }
    Write-Host "Ready: $($file.To)"
}
if ($irisOther -and (Test-Path -LiteralPath $irisOther -PathType Leaf)) {
    Remove-Item -LiteralPath $irisOther
}
foreach ($mod in $retiredMods) {
    [IO.Directory]::CreateDirectory((Split-Path $mod.Parked -Parent)) | Out-Null
    if (Test-Path -LiteralPath $mod.Parked -PathType Leaf) {
        Remove-Item -LiteralPath $mod.Active
    } else {
        Move-Item -LiteralPath $mod.Active -Destination $mod.Parked
    }
}
if ($usesSavedSettings -and (Test-Path -LiteralPath $snapshot -PathType Container)) {
    Copy-Settings $snapshot $GameDir $RestoreSettings.IsPresent
}
if (Test-Path -LiteralPath (Join-Path $GameDir 'options.txt') -PathType Leaf) {
    Set-ClientPreferences $GameDir
}
if (!$usesSavedSettings) { return }
$optionsFile = Join-Path $GameDir 'options.txt'
if (Test-Path -LiteralPath $optionsFile -PathType Leaf) {
    $optionsText = [IO.File]::ReadAllText($optionsFile)
    $updatedOptions = $optionsText -replace '(?m)^preferredGraphicsBackend:[^\r\n]*(?:\r?\n|$)', ''
    if ($updatedOptions -ne $optionsText) { [IO.File]::WriteAllText($optionsFile, $updatedOptions) }
}
$irisSettings = Join-Path $GameDir 'config/iris.properties'
if (!(Test-Path -LiteralPath $irisSettings)) {
    $shaderPack = $addons | Where-Object project -eq 'complementary-reimagined' | Select-Object -ExpandProperty filename
    [IO.Directory]::CreateDirectory((Split-Path $irisSettings -Parent)) | Out-Null
    Set-Content -LiteralPath $irisSettings -Value "enableShaders=true", "shaderPack=$shaderPack" -Encoding ascii
}

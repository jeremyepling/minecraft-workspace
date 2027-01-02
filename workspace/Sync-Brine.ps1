#Requires -Version 7
[CmdletBinding()]
param([switch]$InstallTasks, [switch]$Listen, [switch]$Force, [switch]$Status)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$brine = Join-Path $root 'brine'
$base = Join-Path $brine 'local/pack-deploy'
$revision = Join-Path $base 'installed.txt'
$syncTask = 'brine - publish test profiles'
$voiceTask = 'brine - pack voice'
$previous = if (Test-Path $revision) { (Get-Content $revision -Raw).Trim() }
if ($Status) {
    Write-Output "Installed Brine revision $previous"
    # Task Scheduler reports the wrapper as running even if it never reached Node.
    if ($previous -match '^[a-f0-9]{40}$') {
        $scriptPath = (Join-Path $base $previous 'scripts/pack-voice.mjs').Replace('/', '\')
        $listeners = @(Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object {
            $_.CommandLine -and ($_.CommandLine.Replace('/', '\').Contains($scriptPath, [StringComparison]::OrdinalIgnoreCase) -or
                ($_.CommandLine.Contains('brine_listener.mjs') -and $_.CommandLine.Replace('/', '\').Contains(
                    (Join-Path $base $previous 'profiles.json').Replace('/', '\'), [StringComparison]::OrdinalIgnoreCase)))
        })
        Write-Output "Brine listeners on installed revision: $($listeners.Count)"
        if ($listeners.Count -ne 1) { Write-Warning 'Expected one Brine listener. Check the pack voice task and voice-error.txt.' }
    }
    Get-ScheduledTask -TaskName $syncTask,$voiceTask -ErrorAction SilentlyContinue | Select-Object TaskName, State
    return
}
if ($Listen) {
    if ($previous -notmatch '^[a-f0-9]{40}$') { return }
    $env:BRINE_VOICE_STATE = Join-Path $brine 'local/pack-voice'
    $env:BRINE_REVISION_FILE = $revision
    $env:BRINE_REVISION = $previous
    $hostDir = Join-Path $base $previous
    # During the ID migration, the old host may still serve an open game until the profile handoff.
    # It uses a different revision signal. Never start a second copy that cannot stop on upgrade.
    if (!(Test-Path -LiteralPath "$hostDir/scripts/brine-voice.mjs" -PathType Leaf)) { return }
    if (!(Test-Path -LiteralPath "$hostDir/release.json")) {
        # Preserve the previous single-host installation until its one-time migration.
        if ((Test-Path -LiteralPath "$base/routing-v1") -or !(Test-Path -LiteralPath "$base/registered.json")) { return }
        & node "$hostDir/scripts/pack-voice.mjs" "$hostDir/profiles.json"
        exit $LASTEXITCODE
    }
    & node "$PSScriptRoot/tools/playtest/brine_listener.mjs" "$hostDir/profiles.json"
    exit $LASTEXITCODE
}
if ($InstallTasks) {
    # Interactive, non-elevated user only. An idle listener never opens a microphone.
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $triggers = @(
        New-ScheduledTaskTrigger -AtLogOn -User $user
        New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 2)
    )
    $pwsh = Join-Path $env:LOCALAPPDATA 'Microsoft/WindowsApps/pwsh.exe'
    if (!(Test-Path -LiteralPath $pwsh)) { $pwsh = Join-Path $PSHOME 'pwsh.exe' }
    # A console subsystem process can open Windows Terminal before it reads -WindowStyle.
    $launcher = Join-Path $env:LOCALAPPDATA 'PCMaintenance\BackgroundTasks\BackgroundPowerShell7.exe'
    $fallback = !(Test-Path -LiteralPath $launcher -PathType Leaf)
    if ($fallback) {
        $launcher = (Get-Command pythonw.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    }
    $prefix = '-I -c "import subprocess,sys; sys.exit(subprocess.call(sys.argv[1:], creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))" "' + $pwsh + '" '
    foreach ($task in $syncTask,$voiceTask) {
        $oldArgs = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $PSCommandPath + '"'
        $argsLine = $oldArgs.Replace($PSCommandPath, (Join-Path $PSScriptRoot 'Start-BrineTask.ps1'))
        if ($task -eq $voiceTask) { $argsLine += ' -Listen'; $oldArgs += ' -Listen' }
        $wrapped = $prefix + $argsLine
        $taskArgs = if ($fallback) { $wrapped } else { $argsLine }
        $action = New-ScheduledTaskAction -Execute $launcher -Argument $taskArgs -WorkingDirectory $PSScriptRoot
        $existing = Get-ScheduledTask -TaskName $task -TaskPath '\' -ErrorAction SilentlyContinue
        if ($existing -and (@($existing.Actions).Count -ne 1 -or $existing.Actions[0].Arguments -notin @($argsLine,$oldArgs,$wrapped))) {
            throw "Existing task has a different command: $task"
        }
        Register-ScheduledTask -TaskName $task -Action $action -Trigger $triggers -Settings $settings -Principal $principal -Force | Out-Null
    }
}
$null = New-Item -ItemType Directory -Path $base -Force
$lock = [IO.File]::Open("$base/sync.lock",'OpenOrCreate','ReadWrite','None')
try {
    function Get-BrinePublishedRevision {
        if ((git -C $brine branch --show-current) -ne 'main') { return }
        $head = git -C $brine rev-parse HEAD
        if ($head -notmatch '^[a-f0-9]{40}$' -or $head -ne (git -C $brine rev-parse refs/remotes/origin/main)) { return }
        if ((git -C $brine remote get-url origin) -ne 'https://github.com/jeremyepling/brine.git') { return }
        # Leave the private lab launcher and unrelated work alone.
        if (git -C $brine status --porcelain -- pack-client scripts ':!scripts/Start-Chat.ps1') { return }
        return $head
    }
    $head = Get-BrinePublishedRevision
    if (!$head) {
        if ($Force) { throw 'Use a clean published Brine main for deployment.' }
        return
    }
    $profiles = if ($env:PLAYTEST_PROFILES_DIR) { $env:PLAYTEST_PROFILES_DIR } else { Join-Path $env:APPDATA 'ModrinthApp/profiles' }
    $enrolled = [ordered]@{
        'fabric-2612' = Join-Path $profiles '26.1.2 Fabric'
        'neoforge-2612' = Join-Path $profiles '26.1.2 NeoForge'
        'fabric-263' = Join-Path $profiles '26.3 Fabric'
    }
    $extras = & python -B "$PSScriptRoot/tools/playtest/brine_profiles.py" list
    if ($LASTEXITCODE) { throw 'Cannot resolve registered brine profiles.' }
    foreach ($entry in ($extras | ConvertFrom-Json)) { $enrolled[$entry.key] = $entry.path }
    $registry = Join-Path $base 'registered.json'
    $version = (Get-Content -Raw -LiteralPath "$brine/pack-client/version.txt").Trim()
    $hostDir = Join-Path $base $head
    $migrate = !(Test-Path -LiteralPath "$hostDir/release.json")
    if ($Force -or $head -ne $previous -or $migrate) {
        $env:GIT_TERMINAL_PROMPT = '0'
        $env:GCM_INTERACTIVE = 'never'
        $remote = git -C $brine ls-remote --heads origin refs/heads/main
        if ($LASTEXITCODE -ne 0 -or !$remote -or ($remote -split '\s+')[0] -ne $head) { throw 'Brine main has not been verified at origin.' }
    }
    $proof = & python -B "$PSScriptRoot/tools/brine_release.py" prepare $head
    if ($LASTEXITCODE -or !$proof) { throw 'Brine needs a passing Full main build.' }
    $verified = ($proof | Select-Object -Last 1) | ConvertFrom-Json -AsHashtable
    function Test-BrineClients($keys) {
        foreach ($key in $keys) {
            $path = $enrolled[$key]
            $target = switch ($key) {
                'fabric-2612' { '26.1.2-fabric' }
                'neoforge-2612' { '26.1.2-neoforge' }
                'fabric-263' { '26.3-fabric' }
                default {
                    $entry = ($extras | ConvertFrom-Json) | Where-Object key -eq $key
                    "$($entry.game)-$($entry.loader)"
                }
            }
            if ($key -notin @('fabric-2612','neoforge-2612','fabric-263') -and $entry.hostOnly) { continue }
            $expected = $verified["brine-$target-$version.jar"]
            if (!$expected) { return $false }
            if ($key -notin @('fabric-2612','neoforge-2612','fabric-263') -and $entry.automatic) {
                $file = Join-Path $path "mods/$($entry.file)"
                if ($entry.version -ne $version -or $entry.sha512 -ne $expected -or !(Test-Path -LiteralPath $file -PathType Leaf) -or
                    (Get-FileHash -LiteralPath $file -Algorithm SHA512).Hash -ne $entry.sha512) { return $false }
                continue
            }
            $jar = Join-Path $path "mods/brine-$target-$version.jar"
            $receipt = Join-Path $path '.playtest-builds/brine.sha512'
            if (!(Test-Path -LiteralPath $jar -PathType Leaf) -or
                (Get-FileHash -LiteralPath $jar -Algorithm SHA512).Hash -ne $expected -or
                !(Test-Path -LiteralPath $receipt -PathType Leaf) -or
                (Test-Path -LiteralPath "$path/.playtest-builds/brine.pending.jar") -or
                (Get-FileHash -LiteralPath $jar -Algorithm SHA512).Hash -ne [IO.File]::ReadAllText($receipt).Trim()) {
                return $false
            }
        }
        return $true
    }
    $map = $enrolled | ConvertTo-Json
    $defaultsReady = Test-BrineClients @('fabric-2612','neoforge-2612','fabric-263')
    $clientsReady = $defaultsReady -and (Test-BrineClients (($extras | ConvertFrom-Json) | ForEach-Object key))
    $changed = $migrate -or !(Test-Path -LiteralPath "$hostDir/profiles.json") -or
        ([IO.File]::ReadAllText("$hostDir/profiles.json").Trim() -cne $map.Trim()) -or !(Test-Path -LiteralPath $registry) -or ([IO.File]::ReadAllText($registry) -cne $extras)
    if (!$Force -and $clientsReady -and !$changed -and $head -eq $previous) {
        if ($InstallTasks) { Start-ScheduledTask -TaskName $voiceTask }
        return
    }
    if ($Force -or !$clientsReady -or $head -ne $previous) {
        $buildOptions = if ($head -eq $previous -and !$Force -and $defaultsReady) { @{RegisteredOnly=$true} } else { @{AllProfiles=$true} }
        $deployment = @{Revision=$head; Verified=$verified; Pending=[Collections.Generic.List[string]]::new()}
        & "$PSScriptRoot/Build-PlaytestMod.ps1" brine @buildOptions -Deployment $deployment *>&1 | Tee-Object -FilePath "$base/latest.log"
        if ($deployment.Pending.Count) {
            "Queued $head until profiles are available: $($deployment.Pending -join ', ')" | Tee-Object -FilePath "$base/latest.log" -Append
            return
        }
        if ($LASTEXITCODE) { throw 'Brine deployment incomplete. Will retry.' }
        # A managed upgrade can change an auto-detected jar's version, name and digest.
        # Check the same profile identities before accepting the freshly verified bytes.
        $after = & python -B "$PSScriptRoot/tools/playtest/brine_profiles.py" list
        if ($LASTEXITCODE) { throw 'Cannot verify registered brine profiles.' }
        $beforeKeys = $extras | ConvertFrom-Json | Select-Object key,path,game,loader | ConvertTo-Json
        $afterKeys = $after | ConvertFrom-Json | Select-Object key,path,game,loader | ConvertTo-Json
        if ($beforeKeys -cne $afterKeys) { throw 'Profile enrollment changed during deployment. Will retry.' }
        $extras = $after
        if (!(Test-BrineClients $enrolled.Keys)) { throw 'Brine deployment incomplete. Will retry.' }
    }
    if ((Get-BrinePublishedRevision) -ne $head) { throw 'Brine revision changed. Will retry.' }
    $confirmed = & python -B "$PSScriptRoot/tools/playtest/brine_profiles.py" list
    if ($LASTEXITCODE -or $confirmed -cne $extras) { throw 'Profile enrollment changed during deployment. Will retry.' }
    [IO.File]::WriteAllText("$base/routing-v1", "digest")
    $map | Set-Content -LiteralPath "$hostDir/profiles.tmp" -Encoding utf8
    [IO.File]::Move("$hostDir/profiles.tmp", "$hostDir/profiles.json", $true)
    # The running Node process reads the map at startup. Signal the existing stop hook
    # even for profile-only changes where the published git revision stays the same.
    if ($changed -and $head -eq $previous) {
        try {
            [IO.File]::WriteAllText($revision, 'reload')
            for ($i=0; $i -lt 24; $i++) {
                if ((Get-ScheduledTask -TaskName $voiceTask -ErrorAction SilentlyContinue).State -ne 'Running') { break }
                Start-Sleep -Milliseconds 500
            }
            if ($i -eq 24) { throw 'Listener still shutting down. Will retry.' }
        } finally { [IO.File]::WriteAllText($revision,$head) }
    }
    [IO.File]::WriteAllText("$revision.tmp",$head)
    [IO.File]::Move("$revision.tmp",$revision,$true)
    if ((Get-ScheduledTask -TaskName $voiceTask -ErrorAction SilentlyContinue).State -in @("Ready","Running")) {
        if ($previous -and $previous -ne $head) { Start-Sleep -Seconds 5 }
        Start-ScheduledTask -TaskName $voiceTask
    }
    [IO.File]::WriteAllText("$registry.tmp",$extras)
    [IO.File]::Move("$registry.tmp",$registry,$true)
    if ($head -ne $previous) {
        & python -B "$PSScriptRoot/tools/playtest/riverside_build_wake.py" $brine brine $head
    }
    Write-Output "Installed brine $head"
} catch {
    [IO.File]::WriteAllText("$base/last-error.txt", (Get-Date -Format o) + ' ' + $_.Exception.Message)
    throw
} finally {
    $lock.Dispose()
}

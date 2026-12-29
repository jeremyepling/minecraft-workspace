#Requires -Version 7
[CmdletBinding()]
param([switch]$InstallTasks, [switch]$Listen, [switch]$Force, [switch]$Status)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$studio = Join-Path $root 'minecraft-world-studio'
$base = Join-Path $studio 'local/pack-deploy'
$revision = Join-Path $base 'installed.txt'
$syncTask = 'Minecraft World Studio - publish test profiles'
$voiceTask = 'Minecraft World Studio - pack voice'
$previous = if (Test-Path $revision) { (Get-Content $revision -Raw).Trim() }
if ($Status) {
    Write-Output "Installed Studio revision $previous"
    Get-ScheduledTask -TaskName $syncTask,$voiceTask -ErrorAction SilentlyContinue | Select-Object TaskName, State
    return
}
if ($Listen) {
    if ($previous -notmatch '^[a-f0-9]{40}$') { return }
    $env:WORLDSTUDIO_CHECKOUT = $studio
    $env:WORLDSTUDIO_VOICE_STATE = Join-Path $studio 'local/pack-voice'
    $env:WORLDSTUDIO_REVISION_FILE = $revision
    $env:WORLDSTUDIO_REVISION = $previous
    $hostDir = Join-Path $base $previous
    & node "$hostDir/scripts/pack-voice.mjs" "$hostDir/profiles.json"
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
    foreach ($task in $syncTask,$voiceTask) {
        $oldArgs = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $PSCommandPath + '"'
        $argsLine = $oldArgs.Replace($PSCommandPath, (Join-Path $PSScriptRoot 'Start-WorldStudioTask.ps1'))
        if ($task -eq $voiceTask) { $argsLine += ' -Listen'; $oldArgs += ' -Listen' }
        $action = New-ScheduledTaskAction -Execute $pwsh -Argument $argsLine -WorkingDirectory $PSScriptRoot
        $existing = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
        if ($existing -and $existing.Actions.Arguments -notcontains $argsLine -and $existing.Actions.Arguments -notcontains $oldArgs) { throw "Existing task has a different command: $task" }
        Register-ScheduledTask -TaskName $task -Action $action -Trigger $triggers -Settings $settings -Principal $principal -Force | Out-Null
    }
}
$null = New-Item -ItemType Directory -Path $base -Force
$lock = [IO.File]::Open("$base/sync.lock",'OpenOrCreate','ReadWrite','None')
try {
    function Get-StudioPublishedRevision {
        if ((git -C $studio branch --show-current) -ne 'main') { return }
        $head = git -C $studio rev-parse HEAD
        if ($head -notmatch '^[a-f0-9]{40}$' -or $head -ne (git -C $studio rev-parse refs/remotes/origin/main)) { return }
        if ((git -C $studio remote get-url origin) -ne 'https://github.com/jeremyepling/minecraft-world-studio.git') { return }
        # Leave the private lab launcher and unrelated work alone.
        if (git -C $studio status --porcelain -- pack-client scripts ':!scripts/Start-Chat.ps1') { return }
        return $head
    }
    $head = Get-StudioPublishedRevision
    if (!$head) {
        if ($Force) { throw 'Use a clean published Studio main for deployment.' }
        return
    }
    if (!$Force -and $head -eq $previous) {
        if ($InstallTasks) { Start-ScheduledTask -TaskName $voiceTask }
        return
    }
    $env:GIT_TERMINAL_PROMPT = '0'
    $env:GCM_INTERACTIVE = 'never'
    $remote = git -C $studio ls-remote --heads origin refs/heads/main
    if ($LASTEXITCODE -ne 0 -or !$remote -or ($remote -split '\s+')[0] -ne $head) { throw 'Studio main has not been verified at origin.' }
    $hostDir = Join-Path $base $head
    $null = New-Item -ItemType Directory -Path "$hostDir/scripts/voice" -Force
    foreach ($file in 'pack-voice.mjs','studio-voice.mjs','studio-supplies.mjs','studio-git.mjs','codex-runtime.mjs','voice/WindowsVoiceHost.cs','voice/WindowsAudio.cs') {
        Copy-Item -LiteralPath "$studio/scripts/$file" -Destination "$hostDir/scripts/$file"
    }
    $profiles = if ($env:PLAYTEST_PROFILES_DIR) { $env:PLAYTEST_PROFILES_DIR } else { Join-Path $env:APPDATA 'ModrinthApp/profiles' }
    @{
        'ultimate' = 'D:/Minecraft/CurseForge/minecraft/Instances/Create Ultimate Selection 2 _ Create Aeronautics  Create Addons & Aeronautics Addons'
        'fabric-2612' = Join-Path $profiles '26.1.2 Fabric'
        'neoforge-2612' = Join-Path $profiles '26.1.2 NeoForge'
        'fabric-263' = Join-Path $profiles '26.3 Fabric'
    } | ConvertTo-Json | Set-Content -LiteralPath "$hostDir/profiles.json" -Encoding utf8
    & "$PSScriptRoot/Build-PlaytestMod.ps1" world-studio -AllProfiles *>&1 | Tee-Object -FilePath "$base/latest.log"
    if ($LASTEXITCODE -ne 0 -or (Get-StudioPublishedRevision) -ne $head) { throw 'Studio deployment incomplete. Will retry.' }
    [IO.File]::WriteAllText("$revision.tmp",$head)
    [IO.File]::Move("$revision.tmp",$revision,$true)
    if (Get-ScheduledTask -TaskName $voiceTask -ErrorAction SilentlyContinue) {
        if ($previous -and $previous -ne $head) { Start-Sleep -Seconds 5 }
        Start-ScheduledTask -TaskName $voiceTask
    }
    Write-Output "Installed World Studio $head"
} catch {
    [IO.File]::WriteAllText("$base/last-error.txt", (Get-Date -Format o) + ' ' + $_.Exception.Message)
    throw
} finally {
    $lock.Dispose()
}

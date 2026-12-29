# Playtest world copies

The Windows watcher seeds a new Minecraft 26.1.2 world into the other Modrinth profile after Minecraft closes the world. Create the world in either profile and use **Save and Quit to Title**. A normal scan starts within five seconds. When the copy finishes, it appears in the other profile's Singleplayer list. Reopen that list if it was already displayed. Large worlds take longer to copy.

The watcher gives the new world its own directory and leaves existing worlds and subsequent progress on each loader alone. If both profiles use the same save folder name, a copy uses a suffix such as `(from NeoForge)`. Minecraft displays the title from the original world metadata. The destination needs compatible mods and datapacks to load the copied world correctly, including any loader-specific content used before the first close.

## Set up

If the task is already running, keep its existing launcher and state directory. Use the setup below only when installing or recreating the task. On a PC with Automation Display Guard, select its trusted console-free PowerShell launcher in the marked line to keep the watcher out of Windows Terminal. Use the regular hidden Windows PowerShell command on a PC without that launcher.

Install the shared workspace scripts first. Set the two exact profile folder paths if Modrinth gave either instance a different folder name. Initialize with both profiles installed. This records the worlds already present without copying them. Keep the state directory between runs and updates, since it records which worlds have already been copied.

```powershell
$worldScript = 'C:\code\minecraft\workspace\Copy-PlaytestWorlds.ps1'
$modrinthProfiles = Join-Path $env:APPDATA 'ModrinthApp\profiles'
$neoForge = Join-Path $modrinthProfiles '26.1.2 NeoForge'
$fabric = Join-Path $modrinthProfiles '26.1.2 Fabric'
$worldState = 'C:\code\minecraft\workspace\.tmp\playtest-world-copies-26.1.2'
$taskName = 'Minecraft 26.1.2 Playtest World Copies'

& $worldScript -Action Initialize -NeoForgeProfile $neoForge -FabricProfile $fabric -StateDirectory $worldState

$taskUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$taskPowerShell = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
# With Automation Display Guard, uncomment this line after verifying the installed launcher.
# $taskPowerShell = Join-Path $HOME 'AutomationDisplayGuard\BackgroundPowerShell.exe'
if (!(Test-Path -LiteralPath $taskPowerShell -PathType Leaf)) { throw 'Check the watcher launcher path.' }
$taskArguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Action Watch -NeoForgeProfile "{1}" -FabricProfile "{2}" -StateDirectory "{3}"' -f $worldScript, $neoForge, $fabric, $worldState
$taskAction = New-ScheduledTaskAction -Execute $taskPowerShell -Argument $taskArguments
$taskTrigger = New-ScheduledTaskTrigger -AtLogOn -User $taskUser
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $taskUser -LogonType Interactive -RunLevel Limited
$taskSettings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $taskAction -Trigger $taskTrigger -Principal $taskPrincipal -Settings $taskSettings
Start-ScheduledTask -TaskName $taskName
```

Inspect the configured launcher with `(Get-ScheduledTask -TaskName $taskName).Actions.Execute`. Check the task and the copy log with `Get-ScheduledTask -TaskName $taskName` and `Get-Content (Join-Path $worldState 'world-copies.log') -Tail 20`. To pause automatic copying, use `Stop-ScheduledTask -TaskName $taskName`. Use `Start-ScheduledTask -TaskName $taskName` to resume this session, or sign in again to start it at Windows logon.

The watcher uses the Windows directory ID to recognize a save even if its folder is renamed. It holds Minecraft's `session.lock` exclusively while copying. If a source world remains open, it can copy after a later close. The task stages each world in `.playtest-world-copies` inside the destination profile and publishes the complete directory into `saves` in one rename. Keep that staging location intact while the watcher runs so it can recover an interrupted copy.

Run the save-isolated regression check from the workspace configuration checkout.

```powershell
./workspace/tests/Test-CopyPlaytestWorlds.ps1 -TestRoot C:/code/minecraft/workspace/.tmp
```

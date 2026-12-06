# Frenchies Playtest world copies

The Windows watcher seeds a new Minecraft 26.1.2 world into the other Modrinth profile after Minecraft closes the world. Create the world in either profile and use **Save and Quit to Title**. A normal scan starts within five seconds. When the copy finishes, it appears in the other profile's Singleplayer list. Reopen that list if it was already displayed. Large worlds take longer to copy.

The watcher gives the new world its own directory and leaves existing worlds and subsequent progress on each loader alone. If both profiles use the same save folder name, a copy uses a suffix such as `(from OpenGL)`. Minecraft displays the title from the original world metadata. The destination needs compatible mods and datapacks to load the copied world correctly, including any loader-specific content used before the first close.

## Set up

Install the shared workspace scripts first. Set the two exact profile folder paths if Modrinth gave either instance a different folder name. Initialize with both profiles installed. This records the worlds already present without copying them. Keep the state directory between runs and updates, since it records which worlds have already been copied.

```powershell
$worldScript = 'C:\code\minecraft\workspace\Copy-PlaytestWorlds.ps1'
$modrinthProfiles = Join-Path $env:APPDATA 'ModrinthApp\profiles'
$openGL = Join-Path $modrinthProfiles 'Frenchies Playtest 26.1.2 (OpenGL)'
$fabric = Join-Path $modrinthProfiles 'Frenchies Playtest 26.1.2 (Fabric)'
$worldState = 'C:\code\minecraft\workspace\.tmp\frenchies-world-copies-26.1.2'
$taskName = 'Frenchies Playtest World Copies 26.1.2'

& $worldScript -Action Initialize -OpenGLProfile $openGL -FabricProfile $fabric -StateDirectory $worldState

$taskUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$taskPowerShell = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$taskArguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Action Watch -OpenGLProfile "{1}" -FabricProfile "{2}" -StateDirectory "{3}"' -f $worldScript, $openGL, $fabric, $worldState
$taskAction = New-ScheduledTaskAction -Execute $taskPowerShell -Argument $taskArguments
$taskTrigger = New-ScheduledTaskTrigger -AtLogOn -User $taskUser
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $taskUser -LogonType Interactive -RunLevel Limited
$taskSettings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $taskAction -Trigger $taskTrigger -Principal $taskPrincipal -Settings $taskSettings
Start-ScheduledTask -TaskName $taskName
```

Check the task and the copy log with `Get-ScheduledTask -TaskName $taskName` and `Get-Content (Join-Path $worldState 'world-copies.log') -Tail 20`. To pause automatic copying, use `Stop-ScheduledTask -TaskName $taskName`. Use `Start-ScheduledTask -TaskName $taskName` to resume this session, or sign in again to start it at Windows logon.

The watcher uses the Windows directory ID to recognize a save even if its folder is renamed. It holds Minecraft's `session.lock` exclusively while copying. If a source world remains open, it can copy after a later close. The task stages each world in `.frenchies-world-copies` inside the destination profile and publishes the complete directory into `saves` in one rename. Keep that staging location intact while the watcher runs so it can recover an interrupted copy.

Run the save-isolated regression check from the workspace configuration checkout.

```powershell
./workspace/tests/Test-CopyPlaytestWorlds.ps1 -TestRoot C:/code/minecraft/workspace/.tmp
```

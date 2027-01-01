#Requires -Version 7
[CmdletBinding()]
param([switch]$Disable)
$ErrorActionPreference = 'Stop'
$name = 'Minecraft Workbench - Riverside gameplay updates'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$python = (Get-Command pythonw.exe -CommandType Application | Select-Object -First 1).Source
$scriptPath = Join-Path $PSScriptRoot 'tools/playtest/riverside_updates.py'
# pythonw has no streams. Use hidden console Python so diagnostics and children work normally.
$arguments = '-I -c "import subprocess,sys; sys.exit(subprocess.call(sys.argv[1:], creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))" "' +
    (Join-Path (Split-Path $python) 'python.exe') + '" -E -s -B "' + $scriptPath + '" --run'
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and (@($existing.Actions).Count -ne 1 -or $existing.Actions[0].Arguments -ne $arguments -or
        $existing.Actions[0].Execute -ne $python)) { throw "Another task owns $name" }
if ($Disable) {
    if ($existing) { Disable-ScheduledTask -InputObject $existing }
    return
}
if ($existing -and $existing.State -eq 'Running') { throw 'An update is in progress.' }
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $PSScriptRoot
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$triggers = @(
    New-ScheduledTaskTrigger -AtLogOn -User $user
    New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Principal $principal -Settings $settings -Description 'Check published gameplay versions, request verified private Riverside updates and apply queued jars while idle.' -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTaskInfo -TaskName $name | Select-Object TaskName,NextRunTime

#Requires -Version 7
[CmdletBinding()]
param([switch]$Disable)
$ErrorActionPreference = 'Stop'
$name = 'Minecraft Workbench Coordinator Events'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$script = Join-Path $PSScriptRoot 'tools/workbench_notify.py'
$python = (Get-Command pythonw.exe -CommandType Application | Select-Object -First 1).Source
$cli = Join-Path (Split-Path $python) 'python.exe'
$arguments = "-E -s -B ""$script"" listen "
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and (@($existing.Actions).Count -ne 1 -or $existing.Actions[0].Execute -ne $python -or
        !$existing.Actions[0].Arguments.StartsWith($arguments))) { throw "A different task owns $name" }
if ($Disable) {
    & $cli -E -s -B $script disable
    if ($LASTEXITCODE) { throw 'Could not disable delivery.' }
    if ($existing) {
        Stop-ScheduledTask -InputObject $existing
        Unregister-ScheduledTask -InputObject $existing -Confirm:$false
    }
    return
}
$thread = [guid]::Parse($env:CODEX_THREAD_ID).ToString()
& $cli -E -s -B $script enable $thread
if ($LASTEXITCODE) { throw 'Enable this from the registered coordinator.' }
$action = New-ScheduledTaskAction -Execute $python -Argument ($arguments + $thread) -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
if ($existing) { Stop-ScheduledTask -InputObject $existing }
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Trigger $trigger -Principal $principal -Description 'Wait for changes to the local Workbench notification inbox and notify the registered Minecraft Coordinator.' -Force | Out-Null
Start-ScheduledTask -TaskName $name

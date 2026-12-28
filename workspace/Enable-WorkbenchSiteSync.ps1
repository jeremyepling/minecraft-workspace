#Requires -Version 7
[CmdletBinding()]
param([switch]$Disable)
$ErrorActionPreference = 'Stop'
$name = 'Minecraft Workbench Site Sync'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$scriptPath = Join-Path $PSScriptRoot 'tools/workbench_site.py'
$python = (Get-Command pythonw.exe -CommandType Application | Select-Object -First 1).Source
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and $existing.Actions[0].Arguments -ne "-B ""$scriptPath"" --watch") {
    throw 'A different task is already using this name.'
}
if ($Disable) {
    if ($existing) {
        Stop-ScheduledTask -InputObject $existing
        Unregister-ScheduledTask -InputObject $existing -Confirm:$false
    }
    return
}
$action = New-ScheduledTaskAction -Execute $python -Argument "-B ""$scriptPath"" --watch" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
if ($existing) { Stop-ScheduledTask -InputObject $existing }
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Trigger $trigger -Principal $principal -Description 'Send changed Workbench summaries to the configured private ChatGPT Site.' -Force | Out-Null
Start-ScheduledTask -TaskName $name

#Requires -Version 7
[CmdletBinding()]
param([switch]$Disable)
$ErrorActionPreference = 'Stop'
$name = 'Minecraft Workbench Checkout Archive'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$entry = Join-Path $PSScriptRoot 'tools/workbench.py'
$python = (Get-Command pythonw.exe -CommandType Application | Select-Object -First 1).Source
$arguments = "-B ""$entry"" archive --apply"
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -ne $arguments -or
        $existing.Actions[0].Execute -ne $python -or $existing.Actions[0].WorkingDirectory -ne $PSScriptRoot)) {
    throw 'A different task already uses this name.'
}
if ($Disable) {
    if ($existing) { Unregister-ScheduledTask -InputObject $existing -Confirm:$false }
    return
}
if ($existing) {
    if (!$existing.Settings.Enabled) { Enable-ScheduledTask -InputObject $existing | Out-Null }
    return
}
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(15) -RepetitionInterval (New-TimeSpan -Minutes 15)
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Trigger $trigger -Principal $principal -Description 'Archive clean, idle Minecraft feature checkouts after verified publication. Keep branches and saved files.' | Out-Null
Start-ScheduledTask -TaskName $name

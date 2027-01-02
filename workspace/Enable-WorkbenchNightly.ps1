#Requires -Version 7
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Disable)
$ErrorActionPreference = 'Stop'
$name = 'Minecraft Workbench - Local nightly regression'
$entry = Join-Path $PSScriptRoot 'tools/workbench_nightly.py'
$hostPath = (Get-Command pwsh.exe -CommandType Application | Select-Object -First 1).Source
$python = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
$arguments = "-WindowStyle Hidden -NoProfile -NonInteractive -Command `"& '$python' -B '$entry' --run; exit `$LASTEXITCODE`""
if (!$PSCmdlet.ShouldProcess($name, $(if ($Disable) { 'Remove task' } else { 'Register daily at 00:30 local time' }))) {
    return
}
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -ne $arguments -or
        $existing.Actions[0].Execute -ne $hostPath -or $existing.Actions[0].WorkingDirectory -ne $PSScriptRoot)) {
    throw 'A different task already uses this name.'
}
if ($Disable) {
    if ($existing) { Unregister-ScheduledTask -InputObject $existing -Confirm:$false }
    return
}
if ($existing) { return }
$action = New-ScheduledTaskAction -Execute $hostPath -Argument $arguments -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Daily -At '00:30'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
# No missed-run catch-up during daytime. Never kill a guarded suite mid-save.
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Settings $settings -Trigger $trigger -Principal $principal -Description 'Incremental offline Workbench checks on clean main. No publication or pack installation.' | Out-Null

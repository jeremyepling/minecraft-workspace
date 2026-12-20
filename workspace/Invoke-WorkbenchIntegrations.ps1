#Requires -Version 7
<#
.SYNOPSIS
Run the Workbench integration matrix, or register the daily check for the current user.
#>
[CmdletBinding(DefaultParameterSetName='Run')]
param(
    [Parameter(ParameterSetName='Register',Mandatory)][switch]$Register,
    [Parameter(ParameterSetName='Register')][datetime]$At = [datetime]::Today.AddHours(3),
    [Parameter(ParameterSetName='Run')][switch]$Offline
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if ($Register) {
    $name = 'Minecraft Workbench integrations'
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $shell = Join-Path $env:ProgramFiles 'PowerShell/7/pwsh.exe'
    if (!(Test-Path -LiteralPath $shell)) { $shell = Join-Path $PSHOME 'pwsh.exe' }
    $action = New-ScheduledTaskAction -Execute $shell -WorkingDirectory $PSScriptRoot -Argument (
        '-NoProfile -NonInteractive -WindowStyle Hidden -File "{0}"' -f $PSCommandPath)
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 12)
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal
    return
}
$folder = [IO.Directory]::CreateDirectory("$PSScriptRoot/.workbench/integrations").FullName
$env:Path = "$PSHOME;$env:Path"
$options = @('integrations','--run','--retry')
if ($Offline) { $options += '--offline' }
$run = Join-Path $folder ('daily-{0}.log' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
try {
    & python -B "$PSScriptRoot/tools/workbench.py" @options *> $run
} finally {
    & python -B "$PSScriptRoot/tools/workbench.py" refresh *>> $run
}

#Requires -Version 7
# Exercise only the preflight of the scripted Windows clients. Never start a game or Gradle.
[CmdletBinding()]
param([string]$Root = (Split-Path $PSScriptRoot -Parent), [string]$Worktree)
$ErrorActionPreference = 'Stop'
if (!$IsWindows) { throw 'Use Windows to test the desktop protection checks.' }
$files = @{
    hammer = @('test_hammer')
    frenchies = @('test_dev_world','test_delivery_multiplayer')
    florafauna = @('test_dev_world','test_husk_multiplayer')
}
$count = 0
foreach ($mod in $files.Keys) {
    $folder = if ($Worktree) { "worktrees/$Worktree" } else { 'main' }
    foreach ($file in $files[$mod]) {
        $path = Join-Path $Root "$mod/$folder/scripts/$file.ps1"
        $errors = $tokens = $null
        $ast = [Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
        if ($errors.Count) { throw $errors[0] }
        $guard = $ast.EndBlock.Statements[2]
        if ($guard -isnot [Management.Automation.Language.IfStatementAst] -or
            $guard.Extent.Text -notmatch 'MINECRAFT_PLAYTEST_INPUT' -or
            $guard.Extent.Text -match 'Start-Process|gradlew|Invoke-Expression') { throw "Missing early guard in $path" }
        if ($file -like '*multiplayer') {
            $launches = $ast.FindAll({
                param($node)
                $node -is [Management.Automation.Language.CommandAst] -and $node.GetCommandName() -eq 'Start-Process'
            }, $true)
            if (!$launches.Count) { throw "Missing multiplayer launcher in $path" }
            foreach ($launch in $launches) {
                if (!$launch.CommandElements.Where({
                    $_ -is [Management.Automation.Language.CommandParameterAst] -and
                    $_.ParameterName -eq 'NoNewWindow' -and $null -eq $_.Argument
                }).Count) { throw "Unexpected console launcher in $path" }
            }
        }
        # Use the real parameters and guard without executing any setup or launch commands.
        $preflight = [scriptblock]::Create('[CmdletBinding(DefaultParameterSetName="Selected")]' + [Environment]::NewLine + $ast.ParamBlock.Extent.Text + [Environment]::NewLine + $guard.Extent.Text)
        $previous = $env:MINECRAFT_PLAYTEST_INPUT, $env:ALSOFT_DRIVERS, $env:JAVA_TOOL_OPTIONS
        try {
            foreach ($target in '1.21.1','26.1.2','26.3','26.4.1') {
                $loaders = if ($file -eq 'test_delivery_multiplayer') { 'neoforge' } else { 'neoforge','fabric' }
                foreach ($loader in $loaders) {
                    $options = @{Target=$target}
                    if ($file -ne 'test_delivery_multiplayer') { $options.Loader = $loader }
                    foreach ($case in 'missing','visible','capture','unmuted','noagent','protected','prepare') {
                        if ($case -eq 'prepare' -and $file -like '*multiplayer') { continue }
                        $env:MINECRAFT_PLAYTEST_INPUT = 'hidden'
                        $env:ALSOFT_DRIVERS = 'null'
                        $env:JAVA_TOOL_OPTIONS = '"-javaagent:C:\Example Path\mouse.jar=hidden" "-javaagent:C:\Example Path\mouse.jar=runtime-25"'
                        switch ($case) {
                            'missing' { $env:MINECRAFT_PLAYTEST_INPUT = $null }
                            'visible' { $env:MINECRAFT_PLAYTEST_INPUT = 'visible' }
                            'capture' { $env:MINECRAFT_PLAYTEST_INPUT = 'capture' }
                            'unmuted' { $env:ALSOFT_DRIVERS = $null }
                            'noagent' { $env:JAVA_TOOL_OPTIONS = '-Dexample=mouse.jar=hidden' }
                            'prepare' { $options.PrepareOnly = $true; $env:JAVA_TOOL_OPTIONS = $null }
                        }
                        $blocked = $false
                        try { & $preflight @options }
                        catch {
                            if ($_.Exception.Message -notmatch 'Invoke-MinecraftCheck.ps1 -Kind ScriptedClient') { throw }
                            $blocked = $true
                        }
                        if ($blocked -ne ($case -notin 'protected','prepare')) { throw "Unexpected result for $mod $file $target $loader $case" }
                        $count++
                    }
                }
            }
        } finally {
            $env:MINECRAFT_PLAYTEST_INPUT, $env:ALSOFT_DRIVERS, $env:JAVA_TOOL_OPTIONS = $previous
        }
    }
}
Write-Output "$count desktop protection checks passed without starting a game."

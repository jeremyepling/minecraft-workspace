#Requires -Version 7
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$workspace = Split-Path -Parent $PSScriptRoot
$checkout = Split-Path -Parent $workspace
$launcher = Join-Path $workspace 'Invoke-MinecraftCheck.ps1'
$classes = Join-Path $workspace '.tools/mouse-tests'
$before = $env:JAVA_TOOL_OPTIONS
$prior = $env:MINECRAFT_PLAYTEST_INPUT
$audioDriver = $env:ALSOFT_DRIVERS
& python -B "$workspace/tools/playtest/mouse/build_guard.py"
& javac --release 17 -d "$classes/stub" "$PSScriptRoot/mouse/GLFW.java" "$PSScriptRoot/mouse/SDLVideo.java" "$PSScriptRoot/mouse/SDLMouse.java" "$PSScriptRoot/mouse/VerifySdl.java"
& javac --release 17 -d "$classes/stub" "$PSScriptRoot/mouse/Options.java" "$PSScriptRoot/mouse/SoundSource.java" "$PSScriptRoot/mouse/LegacyOptions.java" "$PSScriptRoot/mouse/VerifyMusic.java"
& javac --release 17 -d "$classes/stub" "$PSScriptRoot/mouse/Window.java" "$PSScriptRoot/mouse/Minecraft.java" "$PSScriptRoot/mouse/AL10.java" "$PSScriptRoot/mouse/ALC10.java"
& javac --release 17 -d "$classes/real" "$PSScriptRoot/mouse/VerifyBindings.java"
& $launcher -Checkout $checkout -Kind ScriptedClient -Run {
    & java -Xverify:all -cp "$classes/real;$classes/stub" VerifyBindings stub
}
foreach ($case in 'hidden','visible','capture') {
    $kind = if ($case -eq 'hidden') { 'ScriptedClient' } else { 'Client' }
    & $launcher -Checkout $checkout -Kind $kind -RequireMouseCapture:($case -eq 'capture') -Run {
        & java -Xverify:all -cp "$classes/stub" org.lwjgl.glfw.GLFW $case
        if ($case -ne 'capture') { & java -Xverify:all -cp "$classes/stub" VerifySdl $case }
        $expectedDriver = if ($case -eq 'hidden') { 'null' } else { $audioDriver }
        if ($expectedDriver -cne $env:ALSOFT_DRIVERS) { throw "Unexpected OpenAL driver for $case" }
        $soundMode = if ($case -eq 'hidden') { 'hidden' } else { 'music' }
        & java -Xverify:all -cp "$classes/stub" VerifyMusic $soundMode
        if ($case -ne 'hidden') { & java -Xverify:all -cp "$classes/stub" net.minecraft.client.Minecraft }
    }
    if ($before -cne $env:JAVA_TOOL_OPTIONS -or $prior -cne $env:MINECRAFT_PLAYTEST_INPUT -or $audioDriver -cne $env:ALSOFT_DRIVERS) {
        throw 'Leaked launcher settings'
    }
}
& $launcher -Checkout $checkout -Kind Headless -Run {
    & java -Xverify:all -cp "$classes/stub" VerifyMusic normal
}
try {
    & $launcher -Checkout $checkout -Kind ScriptedClient -RequireMouseCapture -Run { throw 'Unsafe override' }
    throw 'Capture allowed in scripted mode'
} catch {
    if ($_.Exception.Message -notlike 'Only -Kind Client*') { throw }
}
try {
    & $launcher -Checkout $checkout -Kind ScriptedClient -Run { throw 'Test interrupted launch' }
} catch {
    if ($_.Exception.Message -ne 'Test interrupted launch') { throw }
}
if ($before -cne $env:JAVA_TOOL_OPTIONS -or $prior -cne $env:MINECRAFT_PLAYTEST_INPUT -or $audioDriver -cne $env:ALSOFT_DRIVERS) {
    throw 'Leaked options after error'
}
$gradle = if ($env:GRADLE_USER_HOME) { $env:GRADLE_USER_HOME } else { "$HOME/.gradle" }
$cache = "$gradle/caches/modules-2/files-2.1/org.lwjgl"
foreach ($lib in Get-ChildItem "$cache/lwjgl-glfw/*/*/lwjgl-glfw-*.jar" | Where-Object Name -Match '^lwjgl-glfw-[\d.]+\.jar$') {
    $version = $lib.Directory.Parent.Name
    $core = Get-ChildItem "$cache/lwjgl/$version/*/lwjgl-$version.jar" | Select-Object -First 1
    if (!$core) { throw "Missing LWJGL core $version" }
    & $launcher -Kind ScriptedClient -Checkout $checkout -Run {
        & java -Xverify:all -cp "$classes/real;$($lib.FullName);$($core.FullName)" VerifyBindings
    }
    Write-Host "Verified GLFW $version"
}
foreach ($lib in Get-ChildItem "$cache/lwjgl-sdl/*/*/lwjgl-sdl-*.jar" | Where-Object Name -Match '^lwjgl-sdl-[0-9.]+(-mojang)?[.]jar$') {
    $version = $lib.Directory.Parent.Name
    $core = Get-ChildItem "$cache/lwjgl/$version/*/lwjgl-$version.jar" | Select-Object -First 1
    if (!$core) { throw "Missing LWJGL core $version" }
    & $launcher -Kind ScriptedClient -Checkout $checkout -Run {
        & java -Xverify:all -cp "$classes/real;$($lib.FullName);$($core.FullName)" VerifyBindings sdl
    }
    Write-Host "Verified SDL $version"
}

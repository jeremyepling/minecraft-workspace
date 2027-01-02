#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Build','Headless','ScriptedClient','Client')][string]$Kind,
    [Parameter(Mandatory)][string[]]$Checkout,
    [switch]$IsolatedRun,
    [ValidatePattern('^[0-9a-f]{32}$')][string]$JobId,
    [string[]]$GradleTarget,
    [string]$MinecraftVersion,
    [ValidateNotNullOrEmpty()][string]$Modpack,
    [switch]$ThirdPartyPackRequested,
    [ValidateSet('client','server','pair')][string]$PackMode,
    [ValidateRange(1,86400)][int]$MemoryWaitSeconds = 1800,
    [switch]$RequireMouseCapture,
    [Parameter(Mandatory)][scriptblock]$Run
)
$ErrorActionPreference = 'Stop'
if ($RequireMouseCapture -and $Kind -ne 'Client') {
    throw 'Only -Kind Client can request real mouse capture.'
}
$lockDir = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot '.locks')).FullName
. "$PSScriptRoot/tools/WorkbenchMemory.ps1"
$requestGiB = 0
if ($Modpack -or $PackMode) {
    if (!$Modpack -or !$PackMode) { throw 'Supply both -Modpack and -PackMode.' }
    $PackMode = $PackMode.ToLowerInvariant()
    if (($PackMode -eq 'server' -and $Kind -ne 'Headless') -or
        ($PackMode -ne 'server' -and $Kind -notin 'Client','ScriptedClient')) {
        throw 'Use Headless for a pack server and a guarded client kind for client or pair.'
    }
    $packJson = & python -B "$PSScriptRoot/tools/workbench_packs.py" $Modpack $PackMode
    if ($LASTEXITCODE) { throw 'Modpack memory review required before launch.' }
    $packPlan = $packJson | ConvertFrom-Json
    if ($packPlan.thirdParty -ne $false -and !$ThirdPartyPackRequested) {
        throw 'Third-party modpack tests require an explicit request from Jeremy. Only then supply -ThirdPartyPackRequested.'
    }
    $requestGiB = [int]$packPlan.reserveGiB
    if ($requestGiB -le 0) { throw 'Invalid modpack memory reservation.' }
    Write-Host "Workbench modpack $packJson"
}
# Select a game JVM for direct launches. Gradle runs on 25 and picks
# the game's toolchain separately, including mixed-version parity runs.
if ($Modpack) {
    if ($MinecraftVersion -and $MinecraftVersion -ne $packPlan.minecraft) { throw 'Modpack Minecraft version mismatch.' }
    $MinecraftVersion = $packPlan.minecraft
}
if ($MinecraftVersion -and $GradleTarget) { throw 'Choose direct Minecraft or Gradle targets, not both.' }
$javaPlan = $null
$standalone = Test-Path -LiteralPath (Join-Path $Checkout[0] 'versions/26.3-fabric/gradle.properties')
if ($MinecraftVersion -or $GradleTarget -or $standalone) {
    $javaArgs = @(if ($MinecraftVersion) { '--direct', $MinecraftVersion } else { $GradleTarget })
    $javaPlan = & python -B "$PSScriptRoot/tools/workbench_java.py" @javaArgs | ConvertFrom-Json
    if ($LASTEXITCODE -or !$javaPlan.home) { throw 'Workbench Java preflight failed. Check the required JDK above.' }
    Write-Host "Workbench Java $($javaPlan.launch) at $($javaPlan.home) for $($javaPlan.targets | ConvertTo-Json -Compress)"
}
$clientCheck = $Kind -in 'Client','ScriptedClient'
# Windows cannot rename a worktree while an idle Gradle daemon watches a
# descendant. Check all inputs before Push-Location changes relative paths.
$linkedRoots = @(
    if ($IsWindows -and !$MinecraftVersion) {
        foreach ($path in $Checkout) {
            $pointer = Join-Path $path '.git'
            if ((Test-Path -LiteralPath $pointer -PathType Leaf) -and
                    (Get-Content -LiteralPath $pointer -TotalCount 1) -match '^gitdir: .*[\\/]worktrees[\\/][^\\/]+$') {
                # Match GetFullPath below even when the checkout uses a Windows 8.3 alias.
                [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $path).ProviderPath)
            }
        }
    }
)
if ($MinecraftVersion -or $clientCheck) {
    $guard = Join-Path $PSScriptRoot '.tools/mouse/mouse.jar'
    & python -B "$PSScriptRoot/tools/playtest/mouse/build_guard.py" --check
    if ($LASTEXITCODE) { throw 'Install the Workbench Java guard before launching.' }
}
$resourceNames = @{}
$keys = if (!$IsolatedRun) {
    foreach ($path in $Checkout) {
        $admin = git -C $path rev-parse --absolute-git-dir
        if ($LASTEXITCODE) { throw "Cannot identify checkout $path" }
        $bytes = [Text.Encoding]::UTF8.GetBytes($admin.ToLowerInvariant())
        $key = 'checkout-' + [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
        $resourceNames[$key] = $path
        $key
    }
}
$required = @($keys | Sort-Object -Unique)
# Client is the interactive desktop. In-process actions and framebuffer captures use ScriptedClient.
if ($Kind -eq 'Client') { $required += 'client' }
if ($Modpack) { $required += 'modpack' }
function Open-Slot($name) {
    try { [IO.File]::Open((Join-Path $lockDir $name),'OpenOrCreate','ReadWrite','None') }
    catch [IO.IOException] {
        if (($_.Exception.GetBaseException().HResult -band 65535) -notin 32,33) { throw }
    }
}
$waiting = ''
$pressureTimer = [Diagnostics.Stopwatch]::new()
$resourceTimer = [Diagnostics.Stopwatch]::new()
$lockTimer = [Diagnostics.Stopwatch]::StartNew()
$checkId = [guid]::NewGuid().ToString('N')
$memoryTrace = @{
    Path = Join-Path $PSScriptRoot ".workbench/memory/$checkId.jsonl"
    Timer = $lockTimer
    Tags = @{
        id = $checkId
        job = $JobId
        kind = $Kind
        java = $javaPlan.launch
        javaTargets = $javaPlan.targets
        policy = 'pack-only'
        pack = if ($Modpack) { $packPlan.pack }
        requestedGiB = $requestGiB
        checkouts = @($Checkout | ForEach-Object {
            $path = [IO.Path]::TrimEndingDirectorySeparator($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($_))
            $relative = [IO.Path]::GetRelativePath((Split-Path $PSScriptRoot), $path)
            if ($relative.StartsWith('..') -or [IO.Path]::IsPathRooted($relative)) { Split-Path $path -Leaf }
            else { $relative }
        })
        packMode = $PackMode
        isolated = $IsolatedRun.IsPresent
        pid = $PID
    }
}
$identity = @{ id = $checkId; job = $JobId; pid = $PID; kind = $Kind; checkouts = $memoryTrace.Tags.checkouts }
if ($Modpack) {
    $identity += @{ pack = $packPlan.pack; packMode = $PackMode; trace = $memoryTrace.Path
        processStartUtcTicks = [string][Diagnostics.Process]::GetCurrentProcess().StartTime.ToUniversalTime().Ticks }
}
$heavy = $GradleTarget -or $clientCheck -or $Modpack -or $standalone -or ($Kind -eq 'Headless' -and !$IsolatedRun)
$startupTimer = [Diagnostics.Stopwatch]::new()
while ($true) {
    $startupTimer.Stop()
    $pressureTimer.Stop()
    $resourceTimer.Stop()
    $held = [Collections.Generic.List[IO.FileStream]]::new()
    $reason = 'shared resource'
    $blocked = 'memory-admission'
    $owner = $null
    $announced = @()
    $detail = ''
    $gameOpen = $heavy -and [bool](Get-Process -Name javaw -ErrorAction SilentlyContinue)
    try {
        foreach ($key in $required) {
            $lock = Open-Slot $key
            if (!$lock) {
                $blocked = $resourceNames[$key] ?? $key
                try { $owner = [IO.File]::ReadAllText((Join-Path $lockDir "$key.owner")) | ConvertFrom-Json } catch {}
                break
            }
            $held.Add($lock)
        }
        $admission = $null
        if ($held.Count -eq $required.Count) {
            $startup = if ($heavy) { $identity }
            $admission = Request-WorkbenchMemory $lockDir $requestGiB $startup $gameOpen
            if ($admission.Stagger) {
                $reason = 'JVM startup spacing'
                $blocked = 'recent launch'
                $owner = $admission.Stagger.Owner
                $startupTimer.Start()
            }
            if ($admission.Wait) {
                $reason = 'memory'
                $blocked = $admission.Wait
                $owner = $admission.Snapshot.reservations | Where-Object id | Select-Object -First 1
                $pressureTimer.Start()
                if ($pressureTimer.Elapsed.TotalSeconds -ge $MemoryWaitSeconds) {
                    Write-WorkbenchMemoryEvent $memoryTrace 'timeout' ($admission.Snapshot + @{
                        startupWaitMs = $startupTimer.ElapsedMilliseconds
                        memoryWaitMs = $pressureTimer.ElapsedMilliseconds
                        resourceWaitMs = $resourceTimer.ElapsedMilliseconds
                    })
                    throw "Workbench memory wait expired before launch ($($admission.Wait))."
                }
            }
        }
        if ($admission.Admitted) {
            if ($admission.Lease) {
                $held.Add($admission.Lease)
                $announced += $admission.Lease.Name + '.owner'
            }
            foreach ($key in $required) {
                try {
                    $file = Join-Path $lockDir "$key.owner"
                    [IO.File]::WriteAllText($file, (ConvertTo-Json -Compress -InputObject $identity))
                    $announced += $file
                } catch { Write-Verbose 'Lock owner unavailable.' }
            }
            $workbenchLockMilliseconds = $lockTimer.ElapsedMilliseconds
            $waits = @{
                startupWaitMs = $startupTimer.ElapsedMilliseconds
                memoryWaitMs = $pressureTimer.ElapsedMilliseconds
                resourceWaitMs = $resourceTimer.ElapsedMilliseconds
            }
            Write-WorkbenchMemoryEvent $memoryTrace 'admitted' ($admission.Snapshot + $waits)
            $probe = $null
            $launcherOutcome = 'error'
            Push-Location -LiteralPath $Checkout[0]
            $previousJavaHome = $env:JAVA_HOME
            $previousPath = $env:PATH
            $previousGradleOptions = $env:GRADLE_OPTS
            $previousInput = $env:MINECRAFT_PLAYTEST_INPUT
            $previousOptions = $env:JAVA_TOOL_OPTIONS
            $previousAudioDriver = $env:ALSOFT_DRIVERS
            $previousPack = $env:WORKBENCH_PACK_PLAN
            $previousHeap = $env:_JAVA_OPTIONS
            try {
                if ($javaPlan) {
                    $env:JAVA_HOME = $javaPlan.home
                    $env:PATH = (Join-Path $env:JAVA_HOME 'bin') + [IO.Path]::PathSeparator + $previousPath
                    if (!$MinecraftVersion) {
                        $homes = $javaPlan.homes.PSObject.Properties.Value -join ','
                        $env:GRADLE_OPTS = ($previousGradleOptions + ' "-Dorg.gradle.java.home=' + $env:JAVA_HOME +
                            '" "-Dorg.gradle.java.installations.paths=' + $homes + '"').Trim()
                    }
                }
                if ($linkedRoots.Count) {
                    $env:GRADLE_OPTS = "$env:GRADLE_OPTS -Dorg.gradle.vfs.watch=false".Trim()
                    # A daemon with its own cache inside the checkout also holds
                    # lock files open. Shared daemons can still be reused.
                    if ($env:GRADLE_USER_HOME) {
                        $gradleCachePath = [IO.Path]::GetFullPath($env:GRADLE_USER_HOME, $PWD.Path)
                        foreach ($linkedRoot in $linkedRoots) {
                            if ($gradleCachePath -eq $linkedRoot -or $gradleCachePath.StartsWith("$linkedRoot\", [StringComparison]::OrdinalIgnoreCase)) {
                                $env:GRADLE_OPTS += ' -Dorg.gradle.daemon=false'
                                break
                            }
                        }
                    }
                }
                if ('Workbench.MemoryProbe' -as [type]) {
                    try {
                        $samplePath = if ($memoryTrace.Path) { [IO.Path]::ChangeExtension($memoryTrace.Path, 'csv') }
                        $probe = [Workbench.MemoryProbe]::new($samplePath)
                    } catch {
                        Write-Warning 'Workbench memory sampling unavailable for this check.' -WarningAction Continue
                    }
                }
                $PSNativeCommandUseErrorActionPreference = $true
                if ($Modpack) {
                    $env:WORKBENCH_PACK_PLAN = $packJson
                    if ($PackMode -ne 'pair') {
                        $env:_JAVA_OPTIONS = "$previousHeap -Xmx$($packPlan.heapsGiB.$PackMode)G".Trim()
                    }
                }
                if ($clientCheck) {
                    if ($RequireMouseCapture) {
                        if ($previousInput -in 'hidden','visible') { throw 'Cannot enable capture inside a protected run.' }
                        $mode = 'capture'
                    } else {
                        $mode = if ($Kind -eq 'ScriptedClient') { 'hidden' } else { 'visible' }
                    }
                    $env:MINECRAFT_PLAYTEST_INPUT = $mode
                    # Keep native audio off the user's output even if sound bypasses Minecraft's mixer.
                    if ($mode -eq 'hidden') { $env:ALSOFT_DRIVERS = 'null' }
                    # Cover direct JVM launches and snapshots of generated client launchers.
                    $env:JAVA_TOOL_OPTIONS = ($previousOptions + ' "-javaagent:' + $guard + '=' + $mode + '"').Trim()
                }
                if ($MinecraftVersion) {
                    $env:JAVA_TOOL_OPTIONS = ($env:JAVA_TOOL_OPTIONS + ' "-javaagent:' + $guard +
                        '=runtime-' + $javaPlan.launch + '"').Trim()
                }
                & $Run
                $launcherOutcome = 'returned'
            } finally {
                if ($Modpack) {
                    $env:WORKBENCH_PACK_PLAN = $previousPack
                    $env:_JAVA_OPTIONS = $previousHeap
                }
                if ($javaPlan) {
                    $env:JAVA_HOME = $previousJavaHome
                    $env:PATH = $previousPath
                }
                if ($javaPlan -or $linkedRoots.Count) { $env:GRADLE_OPTS = $previousGradleOptions }
                $env:JAVA_TOOL_OPTIONS = $previousOptions
                $env:MINECRAFT_PLAYTEST_INPUT = $previousInput
                $env:ALSOFT_DRIVERS = $previousAudioDriver
                Pop-Location
                $summary = @{ runMs = $lockTimer.ElapsedMilliseconds - $workbenchLockMilliseconds }
                if ($probe) {
                    $probe.Dispose()
                    $summary.samples = $probe.Samples
                    $summary.recordedSamples = $probe.Recorded
                    if ($probe.Samples) {
                        $summary.minFreeRamGiB = [math]::Round($probe.LowRam / 1GB, 3)
                        $summary.minFreeCommitGiB = [math]::Round($probe.LowCommit / 1GB, 3)
                    }
                }
                Write-WorkbenchMemoryEvent $memoryTrace $launcherOutcome ($summary + $waits)
            }
            return
        }
    } finally {
        foreach ($file in $announced) { try { [IO.File]::Delete($file) } catch {} }
        foreach ($lock in $held) { $lock.Dispose() }
    }
    $signature = if ($reason -eq "memory") { "$reason/$($owner.id)" } else { "$reason/$blocked/$($owner.id)" }
    if ($waiting -ne $signature) {
        Write-WorkbenchMemoryEvent $memoryTrace 'waiting' (@{
            reason = $reason; resource = $blocked; owner = $owner
        } + ($admission.Snapshot ?? @{}))
        $detail = " ($blocked)"
        if ($owner) { $detail += " held by $($owner.kind) $($owner.id)" }
        Write-Host "Waiting for Workbench $reason for this $Kind run$detail..."
        $waiting = $signature
    }
    if ($reason -eq 'memory') {
        Start-Sleep -Milliseconds 2000
    } elseif ($admission.Stagger) {
        Start-Sleep -Milliseconds $admission.Stagger.Delay
    } else {
        $resourceTimer.Start()
        Start-Sleep -Milliseconds 500
    }
}

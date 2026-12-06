#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$NeoForgeProfile,
    [Parameter(Mandatory)][string]$FabricProfile,
    [Parameter(Mandatory)][string]$StateDirectory,
    [ValidateSet('Initialize', 'Once', 'Watch')][string]$Action = 'Once',
    [ValidateRange(1, 60)][int]$IntervalSeconds = 5
)

$ErrorActionPreference = 'Stop'

# NTFS directory IDs survive renames and distinguish a recreated save from its predecessor.
if (-not ('PlaytestWorldDirectory' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

public static class PlaytestWorldDirectory {
    [StructLayout(LayoutKind.Sequential)]
    private struct FileId {
        public ulong Volume;
        public ulong Low;
        public ulong High;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle CreateFile(string path, uint access, uint share,
        IntPtr security, uint creation, uint flags, IntPtr template);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetFileInformationByHandleEx(SafeFileHandle file,
        int infoClass, out FileId info, int size);

    public static string GetId(string path) {
        const uint shareReadWriteDelete = 7, openExisting = 3, backupSemantics = 0x02000000;
        const int fileIdInfo = 18;
        using (var file = CreateFile(path, 0, shareReadWriteDelete, IntPtr.Zero,
                                     openExisting, backupSemantics, IntPtr.Zero)) {
            FileId info;
            if (file.IsInvalid || !GetFileInformationByHandleEx(file, fileIdInfo,
                    out info, Marshal.SizeOf(typeof(FileId)))) {
                throw new Win32Exception(Marshal.GetLastWin32Error());
            }
            return String.Format("{0:X16}{1:X16}{2:X16}", info.Volume, info.High, info.Low);
        }
    }
}
'@
}

function Assert-OrdinaryDirectory([string]$Path) {
    $attributes = [IO.File]::GetAttributes($Path)
    if (!($attributes -band [IO.FileAttributes]::Directory) -or
        ($attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular directory at $Path"
    }
}

function Copy-WorldContents([string]$From, [string]$To, [switch]$Root) {
    foreach ($entry in [IO.Directory]::EnumerateFileSystemEntries($From)) {
        $name = [IO.Path]::GetFileName($entry)
        if ($Root -and $name -eq 'session.lock') {
            continue
        }
        $attributes = [IO.File]::GetAttributes($entry)
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "World contains a link at $entry"
        }
        $target = Join-Path $To $name
        if ($attributes -band [IO.FileAttributes]::Directory) {
            [IO.Directory]::CreateDirectory($target) | Out-Null
            Copy-WorldContents $entry $target
        } else {
            [IO.File]::Copy($entry, $target)
        }
    }
}

function Save-State($State) {
    $temporaryFile = "$stateFile.tmp"
    $json = $State | ConvertTo-Json -Depth 5
    $bytes = [Text.Encoding]::UTF8.GetBytes($json)
    $stream = [IO.File]::Open($temporaryFile, [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush($true)
    } finally {
        $stream.Dispose()
    }
    if ([IO.File]::Exists($stateFile)) {
        [IO.File]::Replace($temporaryFile, $stateFile, [NullString]::Value)
    } else {
        [IO.File]::Move($temporaryFile, $stateFile)
    }
}

function Write-WorldLog([string]$Message) {
    $line = "$(Get-Date -Format o) $Message"
    [IO.File]::AppendAllText((Join-Path $StateDirectory 'world-copies.log'), "$line`r`n")
    Write-Host $line
}

function Complete-PendingCopy($State) {
    $pending = $State.Pending
    if ($null -eq $pending) {
        return
    }
    $destination = $profiles[1 - [int]$pending.Source]
    Assert-OrdinaryDirectory $destination.Root
    Assert-OrdinaryDirectory $destination.Saves
    if ([IO.Directory]::Exists($destination.Stage)) {
        Assert-OrdinaryDirectory $destination.StageRoot
        Assert-OrdinaryDirectory $destination.Stage
        if ([PlaytestWorldDirectory]::GetId($destination.Stage) -ne $pending.StagedId) {
            throw "The staged copy at $($destination.Stage) was replaced. The pending copy needs inspection."
        }
        $stem = $pending.Name
        for ($number = 0; ; $number++) {
            $name = $stem
            if ($number -gt 0) {
                $label = $profiles[[int]$pending.Source].Label
                $suffix = if ($number -eq 1) { " (from $label)" } else { " (from $label $number)" }
                $length = [Math]::Min($stem.Length, 255 - $suffix.Length)
                if ([char]::IsHighSurrogate($stem[$length - 1])) {
                    $length--
                }
                $name = $stem.Substring(0, $length) + $suffix
            }
            $target = Join-Path $destination.Saves $name
            if (Test-Path -LiteralPath $target) {
                continue
            }
            try {
                [IO.Directory]::Move($destination.Stage, $target)
                Write-WorldLog "Copied '$($pending.Name)' to $($destination.Label) as '$name'."
                break
            } catch [IO.IOException] {
                if (!(Test-Path -LiteralPath $target)) {
                    throw
                }
            }
        }
    }
    # A successful directory rename removes the staging path. Both IDs were committed before it.
    $State.Pending = $null
    Save-State $State
}

function Copy-NewWorlds($State) {
    Complete-PendingCopy $State
    for ($index = 0; $index -lt $profiles.Count; $index++) {
        $source = $profiles[$index]
        $destination = $profiles[1 - $index]
        Assert-OrdinaryDirectory $source.Root
        Assert-OrdinaryDirectory $source.Saves
        foreach ($world in Get-ChildItem -LiteralPath $source.Saves -Directory -Force) {
            if ($world.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                continue
            }
            if ($State.Known -contains [PlaytestWorldDirectory]::GetId($world.FullName)) {
                continue
            }
            $lock = Join-Path $world.FullName 'session.lock'
            $metadata = Join-Path $world.FullName 'level.dat'
            if (![IO.File]::Exists($lock) -or ![IO.File]::Exists($metadata)) {
                continue
            }
            if ([IO.File]::GetAttributes($lock) -band [IO.FileAttributes]::ReparsePoint) {
                continue
            }
            try {
                $session = [IO.File]::Open($lock, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
            } catch [IO.IOException] {
                # Minecraft holds this handle until the world finishes saving and closes.
                continue
            }
            try {
                try {
                    $sourceId = [PlaytestWorldDirectory]::GetId($world.FullName)
                    if ($State.Known -contains $sourceId -or [IO.FileInfo]::new($metadata).Length -eq 0) {
                        continue
                    }
                    Assert-OrdinaryDirectory $destination.Root
                    Assert-OrdinaryDirectory $destination.Saves
                    [IO.Directory]::CreateDirectory($destination.StageRoot) | Out-Null
                    Assert-OrdinaryDirectory $destination.StageRoot
                    if ([IO.Directory]::Exists($destination.Stage)) {
                        # Only an unpublished staging directory can be here after pending recovery.
                        Assert-OrdinaryDirectory $destination.Stage
                        Remove-Item -LiteralPath $destination.Stage -Recurse -Force
                    }
                    [IO.Directory]::CreateDirectory($destination.Stage) | Out-Null
                    Copy-WorldContents $world.FullName $destination.Stage -Root
                    $stagedId = [PlaytestWorldDirectory]::GetId($destination.Stage)
                } catch {
                    if ($Action -ne 'Watch') {
                        throw
                    }
                    if ($worldErrors[$world.FullName] -ne $_.Exception.Message) {
                        $worldErrors[$world.FullName] = $_.Exception.Message
                        Write-WorldLog "Copy of '$($world.FullName)' will retry after error: $($_.Exception.Message)"
                    }
                    continue
                }
                $worldErrors.Remove($world.FullName)
                $State.Known = @($State.Known) + $sourceId + $stagedId
                $State.Pending = [pscustomobject]@{ Source = $index; Name = $world.Name; StagedId = $stagedId }
                Save-State $State
            } finally {
                $session.Dispose()
            }
            Complete-PendingCopy $State
        }
    }
}

$profiles = @(
    foreach ($profile in @(@{ Label = 'NeoForge'; Root = $NeoForgeProfile }, @{ Label = 'Fabric'; Root = $FabricProfile })) {
        $profile.Root = [IO.Path]::GetFullPath($profile.Root).TrimEnd('\')
        $profile.Saves = Join-Path $profile.Root 'saves'
        $profile.StageRoot = Join-Path $profile.Root '.playtest-world-copies'
        $profile.Stage = Join-Path $profile.StageRoot 'incoming'
        $profile
    }
)
if ($profiles[0].Root -eq $profiles[1].Root) {
    throw 'Supply two different profile directories.'
}

$StateDirectory = [IO.Path]::GetFullPath($StateDirectory)
[IO.Directory]::CreateDirectory($StateDirectory) | Out-Null
$stateFile = Join-Path $StateDirectory 'world-copies.json'
$runLock = [IO.File]::Open((Join-Path $StateDirectory 'watcher.lock'), [IO.FileMode]::OpenOrCreate,
    [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
try {
    if (![IO.File]::Exists($stateFile)) {
        if ($Action -ne 'Initialize') {
            throw 'Run Initialize once to record the worlds already in the two profiles.'
        }
        $existing = @(
            foreach ($profile in $profiles) {
                Assert-OrdinaryDirectory $profile.Root
                [IO.Directory]::CreateDirectory($profile.Saves) | Out-Null
                Assert-OrdinaryDirectory $profile.Saves
                foreach ($world in Get-ChildItem -LiteralPath $profile.Saves -Directory -Force) {
                    if (!($world.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                        [PlaytestWorldDirectory]::GetId($world.FullName)
                    }
                }
            }
        )
        Save-State ([pscustomobject]@{ Profiles = @($profiles.Root); Known = $existing; Pending = $null })
        Write-WorldLog "Initialized with $($existing.Count) existing world directories."
    }

    $lastError = $null
    $worldErrors = @{}
    do {
        try {
            $state = [IO.File]::ReadAllText($stateFile) | ConvertFrom-Json
            if ($state.Profiles.Count -ne 2 -or $state.Profiles[0] -ne $profiles[0].Root -or
                $state.Profiles[1] -ne $profiles[1].Root -or $null -eq $state.Known) {
                throw 'The state file does not match these profile directories.'
            }
            if ($Action -eq 'Initialize') {
                break
            }
            Copy-NewWorlds $state
            $lastError = $null
        } catch {
            if ($Action -ne 'Watch') {
                throw
            }
            if ($_.Exception.Message -ne $lastError) {
                $lastError = $_.Exception.Message
                Write-WorldLog "Scan will retry after error: $lastError"
            }
        }
        if ($Action -eq 'Watch') {
            Start-Sleep -Seconds $IntervalSeconds
        }
    } while ($Action -eq 'Watch')
} finally {
    $runLock.Dispose()
}

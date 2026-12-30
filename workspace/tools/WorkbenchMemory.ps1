# The installed workspace is shared by independent Workbench and direct callers.
function Initialize-WorkbenchMemory {
    if (!('Workbench.MemoryStatus' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
namespace Workbench {
    [StructLayout(LayoutKind.Sequential)]
    public struct MemoryStatus {
        public uint Length, Load;
        public ulong TotalPhysical, FreePhysical, CommitLimit, FreeCommit;
        public ulong TotalVirtual, FreeVirtual, ExtendedVirtual;
        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool GlobalMemoryStatusEx(ref MemoryStatus status);
    }

    // Sample Windows headroom while the PowerShell thread is blocked inside Gradle.
    public sealed class MemoryProbe : IDisposable {
        private readonly Timer timer;
        private readonly object gate = new object();
        private bool stopped;
        public int Samples { get; private set; }
        public ulong LowRam { get; private set; } = ulong.MaxValue;
        public ulong LowCommit { get; private set; } = ulong.MaxValue;

        private string path;
        public int Recorded { get; private set; }

        public MemoryProbe(string samplePath) {
            path = samplePath;
            timer = new Timer(Sample, null, 0, 2000);
        }

        private void Sample(object state) {
            lock (gate) {
                if (stopped) return;
                var m = new MemoryStatus { Length = (uint)Marshal.SizeOf<MemoryStatus>() };
                if (!MemoryStatus.GlobalMemoryStatusEx(ref m)) return;
                LowRam = Math.Min(LowRam, m.FreePhysical);
                LowCommit = Math.Min(LowCommit, m.FreeCommit);
                Samples++;
                if (String.IsNullOrEmpty(path)) return;
                // Persist each observation while Gradle runs, including before an abrupt exit.
                try {
                    var header = Recorded == 0 ? "utc,freeRamBytes,freeCommitBytes,totalRamBytes,commitLimitBytes\n" : "";
                    File.AppendAllText(path, header + FormattableString.Invariant(
                        $"{DateTime.UtcNow:O},{m.FreePhysical},{m.FreeCommit},{m.TotalPhysical},{m.CommitLimit}\n"));
                    Recorded++;
                } catch (Exception) { path = null; }
            }
        }

        public void Dispose() {
            timer.Dispose();
            lock (gate) {
                Sample(null);
                stopped = true;
            }
        }
    }
}
'@
    }
}

function Get-WorkbenchMemory {
    Initialize-WorkbenchMemory
    $status = [Workbench.MemoryStatus]::new()
    $status.Length = 64
    if (![Workbench.MemoryStatus]::GlobalMemoryStatusEx([ref]$status)) {
        throw 'Cannot measure Windows memory for Workbench. Check deferred.'
    }
    return $status
}

function Get-WorkbenchStartupDelay($Directory, $Identity, $Sample, $GameOpen) {
    # Called under memory-admission. A short stagger gives a new JVM time
    # to grow before the next sample. This imposes no minimum RAM or commit.
    $path = Join-Path $Directory 'last-launch.json'
    $tick = [Environment]::TickCount64
    $pressure = $Sample.reservedGiB -or $GameOpen -or
        ($null -ne $Sample.freeRamGiB -and [math]::Min($Sample.freeRamGiB, $Sample.freeCommitGiB) -lt 8)
    try {
        if ($pressure -and [IO.File]::Exists($path)) {
            $last = [IO.File]::ReadAllText($path) | ConvertFrom-Json
            $age = $tick - $last.tick
            if ($last.pid -ne $PID -and $age -ge 0 -and $age -lt 4000) {
                return @{ Delay = 4000 - $age; Owner = $last }
            }
        }
        [IO.File]::WriteAllText($path, (ConvertTo-Json -Compress -InputObject ($Identity + @{tick = $tick})))
    } catch { Write-Verbose 'Startup spacing unavailable.' }
}

function Request-WorkbenchMemory($Directory, [int]$GiB, $Identity, $GameOpen) {
    # Serialize sampling and reservation. The launcher's existing file lock
    # helper returns nothing on contention. Never hold this gate during a run.
    $gate = Open-Slot 'memory-admission'
    if (!$gate) { return }
    try {
        $reserved = 0
        $holders = @()
        foreach ($file in [IO.Directory]::GetFiles($Directory, 'memory-*.lease')) {
            $name = [IO.Path]::GetFileName($file)
            $idle = Open-Slot $name
            if ($idle) { $idle.Dispose() }
            else {
                # Metadata is diagnostic only. Count the locked file exactly once,
                # even for older launchers, unreadable metadata or PID reuse.
                $amount = [int]$name.Split('-')[1]
                $reserved += $amount
                $holder = @{ lease = $name; GiB = $amount }
                try {
                    $info = [IO.File]::ReadAllText("$file.owner") | ConvertFrom-Json -AsHashtable
                    $process = Get-Process -Id $info.pid -ErrorAction Stop
                    if ($info.lease -eq $name -and $info.GiB -eq $amount -and
                        $info.processStartUtcTicks -eq [string]$process.StartTime.ToUniversalTime().Ticks) {
                        $holder = $info
                    }
                } catch { Write-Verbose 'Reservation owner unavailable.' }
                $holders += $holder
            }
        }
        $requiredGiB = $reserved + $GiB
        $snapshot = @{ reservedGiB = $reserved; reservations = $holders }
        try {
            $memory = Get-WorkbenchMemory
            $physical = $memory.FreePhysical / 1GB
            $commit = $memory.FreeCommit / 1GB
            $snapshot.freeRamGiB = [math]::Round($physical, 3)
            $snapshot.freeCommitGiB = [math]::Round($commit, 3)
        } catch {
            # Without a pack, Windows memory readings are telemetry only.
            if ($requiredGiB) { throw }
        }

        if ($GiB -and ($memory.TotalPhysical / 1GB -lt $GiB -or $memory.CommitLimit / 1GB -lt $GiB)) {
            throw "A $GiB GiB modpack cannot fit within this PC's Workbench memory budget."
        }
        if ($requiredGiB -and ($physical -lt $requiredGiB -or $commit -lt $requiredGiB)) {
            return @{ Snapshot = $snapshot; Wait = ('{0} GiB requested, {1} GiB reserved, {2:N1} GiB free RAM, {3:N1} GiB free commit' -f
                $GiB, $reserved, $physical, $commit) }
        }
        if ($Identity) {
            $spacing = Get-WorkbenchStartupDelay $Directory $Identity $snapshot $GameOpen
            if ($spacing) { return @{ Stagger = $spacing; Snapshot = $snapshot } }
        }
        if ($GiB -eq 0) { return @{ Admitted = $true; Snapshot = $snapshot } }
        # Only an exclusive handle counts. Reuse files after exits, including crashes.
        for ($slot = 0; ; $slot++) {
            $lease = Open-Slot "memory-$GiB-$slot.lease"
            if ($lease) {
                try {
                    $snapshot.reservation = $Identity + @{ lease = [IO.Path]::GetFileName($lease.Name); GiB = $GiB }
                    [IO.File]::WriteAllText(($lease.Name + '.owner'), (ConvertTo-Json -Compress -InputObject $snapshot.reservation))
                } catch { Write-Verbose 'Reservation owner unavailable.' }
                return @{ Admitted = $true; Lease = $lease; Snapshot = $snapshot }
            }
        }
    } finally { $gate.Dispose() }
}

# One writer per check. A missing end event can be cross-checked against live jobs and crash logs.
function Write-WorkbenchMemoryEvent($Trace, $Event, $Details) {
    if (!$Trace.Path) { return }
    try {
        $record = $Trace.Tags + @{
            event = $Event
            utc = [DateTime]::UtcNow.ToString('o')
            elapsedMs = $Trace.Timer.ElapsedMilliseconds
        }
        if ($Details) { $record += $Details }
        $line = ConvertTo-Json -InputObject $record -Compress -Depth 4
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Trace.Path)) | Out-Null
        [IO.File]::AppendAllText($Trace.Path, $line + [Environment]::NewLine)
    } catch {
        $Trace.Path = $null
        Write-Warning 'Workbench memory logging unavailable for this check.' -WarningAction Continue
    }
}

# The installed workspace is shared by independent Workbench and direct callers.
function Get-WorkbenchMemory {
    if (!('Workbench.MemoryStatus' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace Workbench {
    [StructLayout(LayoutKind.Sequential)]
    public struct MemoryStatus {
        public uint Length, Load;
        public ulong TotalPhysical, FreePhysical, CommitLimit, FreeCommit;
        public ulong TotalVirtual, FreeVirtual, ExtendedVirtual;
        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool GlobalMemoryStatusEx(ref MemoryStatus status);
    }
}
'@
    }
    $status = [Workbench.MemoryStatus]::new()
    $status.Length = 64
    if (![Workbench.MemoryStatus]::GlobalMemoryStatusEx([ref]$status)) {
        throw 'Cannot measure Windows memory for Workbench. Check deferred.'
    }
    return $status
}

function Request-WorkbenchMemory($Directory, $Policy, [int]$GiB) {
    # Serialize sampling and reservation. The launcher's existing file lock
    # helper returns nothing on contention. Never hold this gate during a run.
    $gate = Open-Slot 'memory-admission'
    if (!$gate) { return }
    try {
        $memory = Get-WorkbenchMemory
        $reserved = 0
        foreach ($file in [IO.Directory]::GetFiles($Directory, 'memory-*.lease')) {
            $name = [IO.Path]::GetFileName($file)
            $idle = Open-Slot $name
            if ($idle) { $idle.Dispose() }
            else { $reserved += [int]$name.Split('-')[1] }
        }
        $physical = $memory.FreePhysical / 1GB
        $commit = $memory.FreeCommit / 1GB
        if ($memory.TotalPhysical / 1GB -lt ($GiB + $Policy.keepPhysical) -or
            $memory.CommitLimit / 1GB -lt ($GiB + $Policy.keepCommit)) {
            throw "A $GiB GiB check cannot fit within this PC's Workbench memory budget."
        }
        # Free commit alone can admit a whole burst before any JVM grows.
        # Conservatively keep each reservation until its launcher exits.
        if ($physical -lt ($reserved + $GiB + $Policy.keepPhysical) -or
            $commit -lt ($reserved + $GiB + $Policy.keepCommit)) {
            return @{ Wait = ('{0} GiB requested, {1} GiB reserved, {2:N1} GiB free RAM, {3:N1} GiB free commit' -f
                $GiB, $reserved, $physical, $commit) }
        }
        # Only an exclusive handle counts. Reuse files after exits, including crashes.
        for ($slot = 0; ; $slot++) {
            $lease = Open-Slot "memory-$GiB-$slot.lease"
            if ($lease) { return @{ Lease = $lease } }
        }
    } finally { $gate.Dispose() }
}

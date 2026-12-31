# 007. Schedule local checks around existing locks

## Context

Parity writes Gradle outputs in the owning checkout. A different feature worktree can build at the same time. Private consumers of an already assembled jar can also overlap. A shared save, mutable jar or overlapping writer can invalidate the result.

## Decision

[Workbench](../workbench.md#scheduling-checks) stores queue attempts in the same local SQLite database as its history. Foreground dispatchers serialize admission passes in submission order. A separate lease per attempt protects a newly admitted job until its worker exits. The worker also holds its own lease, so recovery requires both leases to be free. It reserves each writer's Git administration directory, so aliases for the same registered checkout share a resource. A blocked writer does not block unrelated work. The [check launcher](../../Invoke-MinecraftCheck.ps1) remains the authority for checkout and interactive desktop locks, including callers outside the queue.

The [parity runner](../../Invoke-MinecraftParity.ps1) verifies pinned inputs under lock and publishes content-addressed copies before releasing it. Consumers depend on one successful attempt and verify a private copy against its complete SHA-512. Field Day preparation also verifies the baseline hash, target, loader and standalone mod set. Cached objects and baselines are never opened as writable game files.

Each worker holds its own exclusive lease through completion. Recovery uses that lease instead of a timeout or a reusable process ID. A retry has a new ID and directory, retains the original attempt and does not automatically replay dependent work. The CLI controls dispatch. Codex MCP and the dashboard remain read-only.

Personal Modrinth profiles share a per-profile byte lock across Workbench and Riverside writers. Match the game directory or the launcher's process ID and start time before changing a personal profile. Unknown clients defer changes. Recheck inventory after acquiring the lock. Retry from verified artifacts and keep the matching Brine host active until all clients are ready. See [Brine deployment](../brine.md).

## Consequences

Only reviewed modpack workloads reserve memory. The earlier global RAM and commit margins delayed ordinary checks. We removed those margins and the general reservation override. Without an active pack, ordinary checks collect [launcher traces](../workbench.md#scheduling-checks) even under pressure and proceed if a Windows sample is unavailable. With an active pack, they respect its reservation.

Independent checkouts still share Windows commit. After simultaneous pack and development JVMs exhausted native memory, we added [memory reservations](../workbench.md#scheduling-checks) to the installed launcher. A short exclusive lock serializes the sample and reservation across callers. Live file handles represent demand even before a JVM grows. Worker exit releases them. A paired pack test reserves both roles at once so the client cannot wait on its own server. Keep [pack guidance](../workbench.md#modpack-memory) pinned to the reviewed export. Test pressure, overlap and recovery in [the memory suite](../../tests/test_workbench_memory.py).

An old result stays inspectable after a retry. A pending attempt whose inputs have changed requires fresh planning. Operators retain local artifacts and logs. The queue does not own gameplay, a desktop session, CI or publication. New job kinds need explicit resource declarations and tests for overlap, isolation and interruption. See the [architecture map](../../ARCHITECTURE.md) and [regressions](../../tests/test_workbench_queue.py).

The [parallel feature pilot](../workbench-pilot.md) records an optional dependency between an initial check and Full parity. It uses the same queue leases and locks. Existing submissions remain independent of the pilot.

For busy SQLite commits, retry the open queue or parity transaction within a bounded wait. The original transaction owns the receipt ID. After a failed worker exits, use both file leases to confirm abandonment before repairing an unfinished receipt. Preserve terminal outcomes and require an explicit retry to start another build.

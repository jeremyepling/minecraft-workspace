# 007. Schedule local checks around existing locks

## Context

Parity writes Gradle outputs in the owning checkout. A different feature worktree can build at the same time. Private consumers of an already assembled jar can also overlap. A shared save, mutable jar or overlapping writer can invalidate the result.

## Decision

[Workbench](../workbench.md#scheduling-checks) stores queue attempts in the same local SQLite database as its history. One foreground dispatcher admits eligible jobs in submission order. It reserves each writer's Git administration directory, so aliases for the same registered checkout share a resource. A blocked writer does not block unrelated work. The [check launcher](../../Invoke-MinecraftCheck.ps1) remains the authority for checkout and interactive desktop locks, including callers outside the queue.

The [parity runner](../../Invoke-MinecraftParity.ps1) verifies pinned inputs under lock and publishes content-addressed copies before releasing it. Consumers depend on one successful attempt and verify a private copy against its complete SHA-512. Field Day preparation also verifies the baseline hash, target, loader and standalone mod set. Cached objects and baselines are never opened as writable game files.

Each worker holds its own exclusive lease through completion. Recovery uses that lease instead of a timeout or a reusable process ID. A retry has a new ID and directory, retains the original attempt and does not automatically replay dependent work. The CLI controls dispatch. Codex MCP and the dashboard remain read-only.

## Consequences

The ordinary workload trial reduces build and headless reservations from 8 to 3 GiB and scripted clients from 12 to 5 GiB. Interactive and reviewed pack limits stay in place. Review [launcher traces](../workbench.md#scheduling-checks) against comparable workloads, memory failures and the existing RAM and commit margins before tuning further. The reservation model still covers simultaneous JVM startup.

Independent checkouts still share Windows commit. After simultaneous pack and development JVMs exhausted native memory, we added [memory reservations](../workbench.md#scheduling-checks) to the installed launcher. A short exclusive lock serializes the sample and reservation across callers. Live file handles represent demand even before a JVM grows. Worker exit releases them. A paired pack test reserves both roles at once so the client cannot wait on its own server. Keep [pack guidance](../workbench.md#modpack-memory) pinned to the reviewed export. Test pressure, overlap and recovery in [the memory suite](../../tests/test_workbench_memory.py).

An old result stays inspectable after a retry. A pending attempt whose inputs have changed requires fresh planning. Operators retain local artifacts and logs. The queue does not own gameplay, a desktop session, CI or publication. New job kinds need explicit resource declarations and tests for overlap, isolation and interruption. See the [architecture map](../../ARCHITECTURE.md) and [regressions](../../tests/test_workbench_queue.py).

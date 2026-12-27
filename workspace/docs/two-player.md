# Two-player Field Day restarts

Use a passing, clean 26.3 Fabric parity job for Hammer, Block & Brush or FloraFauna. From the installed workspace, supply its queue ID and run the matching case.

```powershell
./Invoke-WorkbenchPersistence.ps1 -SourceId $job -TwoPlayers
```

Omit `-TwoPlayers` for the [zero-player station case](workbench.md#save-and-multiplayer-checks). Frenchies keeps its own 1.21.1 NeoForge endurance fixture.

## What runs

The headless runner verifies the cached mod jar and takes one fresh copy of its closed [Field Day baseline](test-worlds.md). JDK 25 compiles the selected test adapter against the bundled Minecraft server, loader, Fabric API and mod. Only the disposable server receives `workbench_probe.jar`. Each server process loads that same probe and the same mod and API jars. No other gameplay mods are included.

Two Survival players join through vanilla spawn preparation and the server player list with embedded network connections. Their names and UUIDs stay fixed for the run. The second process loads their saved profiles in reverse order. It receives no inventory data from the runner. The checks require both players online together, inspect each slot, look for named drops around the station and repeat the final state checks a tick later.

| Mod | Before shutdown | On the reopened copy |
| --- | --- | --- |
| Hammer | The players exchange named Resonant Hammers through item pickups. A receives 3×3 with 32 charge. B receives 5×5 with 17 charge. | Verify both tools, including favorites. Run A's mode cycle through the server handler. A gets Single and B keeps 5×5. Both keep their charges. |
| Block & Brush | The players exchange named Paintbrushes with different paint presets through item pickups. | Verify the complete stored components and read the red and blue presets through BrushMemory. Delete A’s saved palette, Undo once, then delete it again. Verify the full items in both inventories after each step and check that B keeps the original palette. |
| FloraFauna | Give A an active bond and call the Husk death handler with 17 named copper ingots. B keeps three named gold ingots and cannot collect A’s stock. | Verify the marker owner and death ID before A can trigger automatic repairs. Check both inventories and A's weakened bond. B fails again. A recovers exactly 17 ingots and an active bond. A second use pays nothing. |

These cases exercise server behavior with fixture-supplied starting items, a direct pickup callback and a synthetic death hook. They skip external client connections, controls, rendering, a full player death and respawn, and save upgrades. The Block & Brush case exercises palette persistence, deletion and Undo. Applying a paint stroke, undoing an edit and testing FloraFauna Storage Anchor routing require separate checks.

## Evidence

Look for `scenario=field-day-two-player`, `players=2` and two completed phases under **Restarts**. Each phase records join order and hashes of the server log, result and level file. The private run directory is `.workbench/restarts/<run-id>`. Inspect `phase-1.log`, `phase-2.log` and `server/phase-<number>.result` for the first failed assertion. A missing result, mismatched identity, changed archive or unexpected loaded mod fails the run.

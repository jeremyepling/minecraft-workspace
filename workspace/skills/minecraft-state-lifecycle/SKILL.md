---
name: minecraft-state-lifecycle
description: Design, review or test Minecraft features that retain a location, selection, entity, payment or delayed action across events. Use for interruptions, travel, reconnects and multiplayer conflicts.
---

For Field Day persistence checks start each case from a fresh matching copy, then reopen that same copy across the save boundary. Rebuilding it mid-case would erase the state under test. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Ask what can change between starting an action and committing it. Pick the smallest interruption that could produce a wrong result for this feature. Skip this workflow for a purely visual change.

## Identify the owner

Trace the state from input through server mutation and, where applicable, serialization. Name the save, dimension, player, stack, entity or operation revision needed to identify it. Check which values expire, travel with the owner or remain behind. For example, a Block & Brush brush preset travels on the item, a locked stroke expires on transfer and the structure and undo history stay in the original level.

## Challenge one assumption

- **Position.** Keep coordinates, pose and target identical in two levels. Return without using the tool in between. A destination click or automatic hover can mask an old selection. Check before that first refresh and again through normal input.
- **Input.** Interrupt between preview and confirmation or before release. Switch stacks in the same slot or deliver an older reply after the new preview. Check both the visible selection and the actual server mutation.
- **Ownership.** Have a second actor move the remaining structure or receive the item. Keep the original affected cells untouched. Check the actor, recipient and identity as well as total counts.
- **Persistence.** Reopen the saved state while work is pending. Exercise the restored instance. Distinguish decoding a record, loading player data and restarting a world.
- **Cost.** Change refund capacity or available stock after preview. Follow [item custody](../minecraft-item-custody/SKILL.md) for payment and recovery.

## Prove refusal and recovery

Specify the expected cells, item holders, components, charges or history independently of the production planner. Check the first wrong observable result and any delayed effects on the next tick. Then retry under valid conditions and verify one success. For repeatable requests, try a duplicate. A refusal that leaves the world intact can still consume the player's retry.

Use JUnit for pure transitions and bounded search, a server GameTest for live ownership and world effects, and a protected scripted client for gestures, rendering or reconnects. State any path bypassed. A synthetic event can verify a hook. An actual transfer verifies both endpoints. Prefer named cases in the owning mod and keep the wider suite for the combined revision.

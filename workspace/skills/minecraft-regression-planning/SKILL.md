---
name: minecraft-regression-planning
description: Map a Minecraft change to focused regression checks, affected versions, loader and provider combinations, and missing fixtures before running tests.
---

Check `minecraft_watch` and the [automatic selection rules](C:/code/minecraft/workspace/docs/regression-watch.md) first. Reuse matching completed checks, inspect blocked attempts and identify checks outside the automatic scope. A preview launches nothing.

Use `minecraft_maintenance` to prioritize [revision-specific gaps](C:/code/minecraft/workspace/docs/workbench.md#maintenance). Include the relevant [two-player restart](C:/code/minecraft/workspace/docs/two-player.md) for changes affecting exchanged tools or Husk recovery. For performance or rendering, check the active reference and compare matching workloads or scenes.

Use the assigned checkout guide, [testing workflow](C:/code/minecraft/workspace/docs/testing.md) and [world selection](C:/code/minecraft/workspace/docs/test-worlds.md). Read the agreed scope and observable result first. Consult `minecraft_workflows` for the pinned submission and `minecraft_recall` for earlier decisions and failure assertions. Check the current implementation before relying on prior evidence.

1. Use `minecraft_regression_plan` or `python -B tools/workbench.py regress hammer --branch feature/example` from the installed workspace. Verify the base, revision and local edits. Inspect the actual diff, especially deletions and unmapped paths. Path matches are suggestions. Check `minecraft_status` coverage and propose [standalone restart checks](C:/code/minecraft/workspace/docs/workbench.md#save-and-multiplayer-checks) for Hammer mining mode, Paintbrush presets and Storage Anchor links. Include a player interaction test if the change affects how state is created or consumed.
2. For each behavior give the smallest test that could fail on the original implementation. Name preconditions, player action, expected state, one negative control and the exact class or registered selector. Check the source and runner before promising coverage. Request a scenario author for a gap.
3. Choose JUnit for rules, isolated headless GameTests for world changes, and protected scripted clients only for client behavior. Keep independent saves per scenario. Add another mod or station only when its interaction is under test. For optional providers include absence and supported presence, with exact builds and loader constraints.
4. Review registry contracts with minecraft-ecosystem. Apply minecraft-state-lifecycle or minecraft-item-custody where appropriate. Separate Iterate on 1.21.1 NeoForge from Full checks on all applicable targets. A recipe, class or compilation result alone proves no gameplay.
5. Return priorities, check names, assertions, required jars and stations, applicable targets and uncovered cases. Identify what can run concurrently and which outputs must be isolated. The coordinator assigns execution and publishing.

Use [generated actions](C:/code/minecraft/workspace/docs/workbench.md#sequence-exploration) for Hammer tap and hold timing, Frenchies per-item pickup deferral and FloraFauna 1.21.1 NeoForge transaction rollback. Select [two-player GameTests](C:/code/minecraft/workspace/docs/workbench.md#two-player-gametests) for independent Hammer modes, conflicting Block & Brush history or stale FloraFauna chamber menus. Block & Brush registers the journal conflict on NeoForge. Keep live conflicts separate from restart coverage.

For Block & Brush request cancellation or delayed replies, include BrushSequenceTest and propose [seeded exploration](C:/code/minecraft/workspace/docs/workbench.md#sequence-exploration). Keep an accepted selection, Escape and immediate Use on the same stack. Verify that the old reply cannot consume the new request. Also plan the protected Brush Studio client when the input path changes.

For standalone changes use Workbench `integration-change` to select affected shared checks. Run the full four-mod matrix for explicit requests and release preparation. Keep focused gameplay and standalone parity coverage. Workbench isolates combined clients in temporary detached worktrees. Preserve the checkout guards and keep dependent save and reload phases ordered.

## brine client

Use the registered brine checkout or its assigned worktree and workspace/docs/brine.md. Invoke-MinecraftParity.ps1 runs shared Node tests and pack-client builds on the selected targets. Use a matching private host and disposable singleplayer client for gameplay. Keep the 26.3 Fabric lab separate. Field Day, integrated mod suites and toolkit pins apply to the gameplay mods.

For the Block & Brush and Frenchies pilot, compare the planned targets and queued dependencies with the changed paths. Preserve separate gameplay checks and explicit provider gaps. See [merge and gameplay evidence](../../docs/verified-delivery.md).

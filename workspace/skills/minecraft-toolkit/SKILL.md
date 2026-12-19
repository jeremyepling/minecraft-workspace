---
name: minecraft-toolkit
description: Update or audit shared Java modules, source snapshots, revision pins and private packaging for Hammer, Builder’s Workshop, FloraFauna and Frenchies.
---

## Find the correct source

Read the owning checkout guides. Java and the embedding script live in `minecraft-toolkit`. The workspace supplies orchestration. Each consumer declares its namespace, modules, commit and digest in `gradle/toolkit/toolkit.properties`. Discover affected checkouts from these files. Consumers can stay at different revisions.

| Module | Consumers | Verify |
| --- | --- | --- |
| input, radial | Hammer and Builder’s Workshop | Tap, double-tap, hold, selection and release. Check hit boundaries and layout. |
| inventory | Builder’s Workshop, FloraFauna and Frenchies | Use minecraft-item-custody. Check matching stacks, overflow, rejected transfers and both holders after partial acceptance. |

Keep Minecraft APIs, loader events, rendering and game-specific policy in the consumer. Leave generated files in `gradle/toolkit/sources` and `build/generated` to their generators. Avoid adding a runtime mod dependency.

## Develop and pin

Use separate feature worktrees. Run toolkit JUnit with JDK 25 via the workspace check launcher. To iterate before a commit, pass `-PtoolkitDir=<absolute-toolkit-checkout>` to a consumer build. The override reads local sources and does not update pins.

Commit the toolkit after its checks. From its checkout run `./Sync-Toolkit.ps1 -Consumer <consumer-feature-path> -Revision <commit>` for each intended consumer. The script reads committed source. Inspect the diff and run `./Sync-Toolkit.ps1 -Consumer <consumer-feature-path> -Check` to verify the exact pin. If the commit is missing, fetch the owning toolkit ref. An older verified pin is valid. Preserve unrelated consumer changes.

## Coordinate several mods

From `workspace`, run `./Sync-MinecraftToolkit.ps1` to check all four main pins. To update a selected set of feature checkouts together, use the paths for the current task in place of this example.

```powershell
$paths = '../hammer/worktrees/wheel', '../builders-workshop/worktrees/wheel'
$toolkit = '../minecraft-toolkit/worktrees/wheel'
./Sync-MinecraftToolkit.ps1 -ToolkitDir $toolkit -Checkout $paths -Revision HEAD -Update
```

After building, run `./Sync-MinecraftToolkit.ps1 -ToolkitDir $toolkit -Checkout $paths -CheckJars`. Land the original toolkit commit on main before retiring its branch. Squashing it would leave the pins referring to a commit that new clones might lack.

## Verify the shipped result

Remove the local override. Run consumer checks via `Invoke-MinecraftCheck.ps1` with `-PskipPlaytestSync` for disposable builds. Include affected Stonecutter targets. Check packaged jars for the consumer’s private namespace and absence of unrelocated toolkit classes. Run relevant gameplay cases with minecraft-mod-playtest, and confirm loaded mod IDs for combined checks. Keep the toolkit commit reachable on its authorized remote before publishing consumers. Record pins and checks in the handoff.

When checking a consumer in game, build a matching baseline and verify the packaged consumer with its own kit. Follow the [Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

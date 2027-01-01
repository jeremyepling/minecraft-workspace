---
name: minecraft-playtest-profile
description: Update the separate 1.21.1 NeoForge playtest profile and optional 26.1.2 and 26.3 profiles after local builds, manage worlds, and refresh pinned multi-version modpacks.
---

For the standalone mods, follow the [version parity scope](../minecraft-version-parity/SKILL.md). Keep previews on the feature branch for 1.21.1 NeoForge. Before merging, verify all supported targets. Route unclear scope to the coordinator.

For manual Field Day sessions, prefer a fresh copy of the baseline matching the profile's exact Minecraft version, loader and actual providers. Build missing targets from their recipe. Preserve player saves and keep baselines out of profile exports. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

After the [version checks](../minecraft-version-parity/SKILL.md) for a standalone mod, run `./Build-PlaytestMod.ps1 builders-workshop -MergeFrom feature/example` from the installed workspace with the actual mod and branch. This fast-forwards clean main, increments the patch locally for shipped changes and builds and installs 1.21.1 NeoForge. Push main with the patch in the same push, then verify the remote. For a retry after the merge, omit `-MergeFrom`. Relay an optional wider-test reminder once when printed. That reminder covers additional gameplay suites beyond the checks required for the changed feature. After a successful requested multi-version gameplay pass, run `python -B ../../workspace/tools/versioning/bump_patch.py --record-wide-check` from the mod's main checkout.

## Personal controls and display

Use the live workspace for Jeremy's manual profiles. Keep view bobbing off and GUI scale at 4. Use Ctrl+F for JEI search and Ctrl+O for the overlay. The local 26.1.2 Fabric keybind master is `C:\Minecraft\Keybinds\2026-12-11-Fabric-26.1.2\Master.txt`. Keep it and all backups private. Set `MINECRAFT_KEYBIND_MASTER` to use another master. If the default is absent, the script warns and keeps the target's other bindings. SaveSettings updates the 26.3 snapshot independently of this master.

Prepare, Launch, SaveSettings, installed-profile refresh and new exports apply these preferences when settings are available. Ordinary jar sync leaves settings alone. For a new personal pack, launch once and close Minecraft so its mods register their keys. Apply the preferences from the workspace with the actual game directory, loader and version. For example, run

```powershell
./skills/minecraft-playtest-profile/scripts/Invoke-PlaytestProfile.ps1 -Action ApplyPreferences -GameDir 'C:\Minecraft\Modrinth\profiles\26.1.2 Fabric' -MinecraftVersion 26.1.2 -Loader fabric
```

ApplyPreferences backs up changed options beside the original and preserves unrelated settings, pack-specific controls and modifier shortcuts where the master is unbound. Check for conflicting assignments in the target pack. Keep JEI shortcuts on NeoForge even when the Fabric master lists them as unbound. Fabric 26.1.2 needs the pinned JEI release with separate modifier fields. Leave older Fabric JEI bindings and mods alone. ApplyPreferences only edits existing options and never installs mods.

## Everyday manual testing

Use the separate Modrinth instance named `1.21.1 NeoForge`. Create it as a blank custom instance matching Riverside’s loader. Never redirect the instance or its mods folder to Riverside. A requested build can add its own jar to this instance. Check Building Wands’ Cloth Config dependency before launching. Keep personal worlds out of preview builds.

Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request. Use the current local version and verify the actual jar. See [release workflow](../../docs/release-management.md).

From the workspace, run `./Build-PlaytestMod.ps1 all` to update the installed profiles. It packages FloraFauna, Hammer, Frenchies and Block & Brush from their local `main` checkouts and Building Wands from `playtest`. For one mod use `florafauna`, `wands`, `hammer`, `frenchies` or `builders-workshop` in place of `all`. Block & Brush declares the mod ID `block_and_brush`. Use 1.21.1 NeoForge for standalone main and feature builds. Request all installed profiles explicitly with `-AllProfiles`. Use the same 1.21.1 NeoForge preview profile for Building Wands and the Brine pack client. Only verified pack updates go to Riverside. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies, Block & Brush and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build. When Minecraft holds a jar open on Windows, the updater prints `Queued` and a console-free helper installs the latest staged build after the file is released. The affected profile records the result under `.playtest-builds/<mod>.pending.log`. Rerun after a PC restart to resume an interrupted update. Only update the requested profiles.

From the live workspace use `./Build-PlaytestMod.ps1 hammer` or `./Build-PlaytestMod.ps1 -Checkout <feature-checkout>` for 1.21.1 NeoForge. For all installed packs use `./Build-PlaytestMod.ps1 hammer -AllProfiles` on main. For the older pair specify `-Target 26.1.2 -Loader both`. Add `-DryRun` to inspect the tasks.

For Building Wands use `./Build-PlaytestMod.ps1 wands` for `wands/worktrees/playtest` on the fork's `playtest` branch. If it is missing, restore it from origin/playtest using the workspace configuration README. Ordinary Wands main and feature builds skip profile installation. Only for an explicitly requested feature preview, set JDK 25 and pass `-Checkout ../wands/worktrees/<feature>` for a 1.21.1 NeoForge preview. Restore the integrated build with `./Build-PlaytestMod.ps1 wands`. Gradle copies the release artifact selected by Modstitch into the matching installed profile.

A root `build` on a registered checkout updates the 1.21.1 NeoForge test profile. Explicit Gradle target tasks update their matching managed profile. The hook matches an enabled jar by its declared mod ID, replaces stale names even when the contents already match, and prints the destination. Restart Minecraft to load the new bytes. The lifecycle uses Python 3.11+ and the Gradle init script installed by `Install-MinecraftWorkspace.ps1 -InstallCodex`. Pass `-PskipPlaytestSync` on a disposable build. Use `PLAYTEST_PROFILES_DIR` for a different Modrinth profiles root and `MINECRAFT_WORKSPACE` if the shared workspace lives outside `C:/code/minecraft`.

For an eligible standalone gameplay review, use [the Workbench handoff](../../docs/dashboard.md#hand-off-a-gameplay-review) from the installed workspace. Pass the clean parity job, final gameplay request and matching Field Day archive or exact server runtime. Rerun it for each updated revision. Report the revision and Playtest link only after the handoff verifies the button and dry-runs the target. For an absent or stale link, report the concrete blocker and next step. The coordinator owns the final handoff unless another agent is assigned.

For other requested profile packaging, check the build output for `Playtest ready:` for each intended profile and report the checkout or revision and destinations. Package any requested targets still missing.

Keep pack maintenance in the explicit refresh pass. Run `./Refresh-PlaytestPacks.ps1` from the workspace to select versions when changing pins, loaders, or settings, or when asked for fresh `.mrpack` exports. Review newly required dependencies when adding a mod or changing a local jar's dependency declarations.

The full export scripts use the saved 26.3 client snapshot. Save new preferences with `Invoke-PlaytestProfile.ps1 -Action SaveSettings` and refresh the exports to pick them up. The exporter adapts the options data version and companion config filename, leaves machine-specific output and renderer choices to Minecraft, and includes the NeoForge config only on NeoForge. Keep exports containing these preferences local.

Both 26.1.2 profiles and 26.3 Fabric apply the **Stable Test World** rules automatically to new worlds. The other exports include a data pack you can select at world creation. See [world setup](../../PlaytestWorldDefaults.md).

The 26.1.2 Fabric export uses [its own pins](addons-26.1.2-fabric.json) and [export command](scripts/Invoke-FabricPlaytestProfile.ps1). The installed 26.3 Fabric pack has its own index. Use the existing export for local jar refreshes. The world watcher only pairs **26.1.2 Fabric** and **26.1.2 NeoForge**. Profile and archive names use the Minecraft version and loader. After a new world's first Save and Quit, the Windows watcher copies it once into the other profile. Further progress belongs to each copy. See [world copy setup and recovery](../../PlaytestWorldCopies.md) for the task name, status and log.

## Versioned NeoForge exports and development client

Use PowerShell 7 and [Invoke-PlaytestProfile.ps1](scripts/Invoke-PlaytestProfile.ps1). The 26.3 NeoForge development client loads FloraFauna, Block & Brush, Frenchies and Hammer. Its default run directory is `florafauna/main/versions/26.3-neoforge/run/client-main-builders-workshop-frenchies-hammer`. Earlier run directories and saves stay in place. Use `Prepare` when the task only needs the profile files, with `-GameDir` for a different instance on the same game version and loader. Use `Launch` only for a check that requires the visible game or when Jeremy requests a visible session.

[26.3](addons.json), [26.1.2](addons-26.1.2.json), and [1.21.11](addons-1.21.11.json) have separate manifests with release IDs, download URLs, hashes, and required dependencies. Cached downloads can prepare a new directory offline.

- `-Action SaveSettings` snapshots the on-disk client options and supported mod configuration files after the player has saved their preferences. The local snapshot lives under `workspace/.tmp/playtest-profiles`. Server lists, saves, account data, and Xaero map tiles and waypoints stay in the original instance.
- `-Action Launch -Save 'New World'` prepares and opens the named save through the normal workspace client lock. Omit `-Save` to open the title screen. The four mods default to their main checkouts. Pass `-CoreDir`, `-WorkshopDir`, `-FrenchiesDir` or `-HammerDir` to select other checkouts. Use a Frenchies build with optional integration support.
- `-Action Prepare` stages the pinned add-ons and uses the saved settings to fill missing files. Pass `-RestoreSettings` to overwrite preferences with the snapshot. Prepare or restore while the game is closed.
- The 26.3 integration pack keeps Sodium and Lithium active and parks Iris, Xaero's Minimap, and Xaero's World Map in `.playtest-disabled-mods`. The pinned NeoForge's ASM 9.11 hits its operation limit in the Xaero mods. Shaders, maps, waypoints, and settings remain available for a future compatible combination. Review [NeoForge's ASM fix](https://github.com/neoforged/NeoForge/pull/3764) before re-enabling the map mods.
- `-Action CheckVersions` queries Modrinth for current project descriptions and lists compatible releases, pinned versions, and required dependencies. Use `| Format-List` for complete output. It leaves the pins alone. Review the Iris and Sodium dependency ranges before changing either pin. Building Wands uses the official 26.3 NeoForge release from CurseForge alongside Cloth Config.

Restart the development client after changing jars. Read the launch log to confirm the loaded mods.

## Routine modpack refresh

The exports are under `C:\code\minecraft\workspace\builds\playtest-profiles`. Use the same profile script for checks and refreshes.

```powershell
$profileScript = 'C:\code\minecraft\workspace\skills\minecraft-playtest-profile\scripts\Invoke-PlaytestProfile.ps1'
& $profileScript -Action CheckVersions -ChangesOnly
& $profileScript -Action CheckVersions -Loader fabric -ChangesOnly
& $profileScript -Action Refresh -MinecraftVersion 26.3 -PackVersion 1.0.8
& $profileScript -Action Refresh -MinecraftVersion 26.1.2 -PackVersion 1.0.5
& $profileScript -Action Refresh -MinecraftVersion 1.21.11 -PackVersion 1.0.0
```

- A changes-only check reports new Modrinth candidates and omits exact pins and previously reviewed candidates. An empty result means the check found no new Modrinth candidates. Check Building Wands on CurseForge when reviewing a new release.
- Both 26.1.2 exports and the 26.3 NeoForge export include the local builds marked `exports` in [ecosystem.json](../../ecosystem.json). Both refresh scripts accept `-CoreDir`, `-HammerDir`, `-WorkshopDir` and `-FrenchiesDir`. Keep using the validated feature checkout for a fix packaged ahead of main. The exporter checks each local jar's declared mod ID, including `block_and_brush`, and checks generated FloraFauna models and blockstates even with `-SkipBuild`.
- NeoForge refresh runs FloraFauna's `runData` before building its jar in a separate Gradle invocation. It builds the other selected checkouts, verifies pinned downloads, and replaces the exports. Fabric's build generates resources through its NeoForge sibling.
- 26.3 uses Java 25. To update an installed 26.3 or 26.1.2 NeoForge profile, close the game and pass `-InstalledProfile <profile-directory>` with the previous pack's output directory. If the installed profile came from a different export, pass that archive with `-PreviousPack`. The refresh compares managed files to the previous export, backs up changed files, and preserves saves and applies the personal controls and display preferences to existing settings.
- 26.1.2 uses Java 25 and the matching `:26.1.2-neoforge:jar` or `:26.1.2-fabric:jar` task in each mod's `main` checkout.
- 1.21.11 uses Java 21 and the historical FloraFauna checkout at `workspace/builds/playtest-profiles/florafauna-1.21.11`. Its jar contains the original Frenchies and Hammer content. Refresh generates resources and builds the combined jar. Set up the checkout once using the command below or pass an existing checkout with `-CoreDir`.
- Complementary Reimagined is included. The saved shader preference takes effect in packs with Iris enabled. Use `-MinecraftVersion` with `CheckVersions`, or with `Prepare -GameDir <directory>` to stage the selected add-ons.
- Run the routine check or refresh directly, or delegate execution and concise reporting to GPT-6 Luna at low reasoning. Escalate routine pin or compatibility edits to GPT-6.2 Sol at low or medium reasoning. Use GPT-6.3 Astra at medium or high reasoning for difficult conflicts or regressions. A candidate is a release to review. Before changing pins, inspect loader and dependency ranges and run the relevant compatibility check. Check shaders in a disposable client when changing the Iris or Sodium pair.

A Modrinth `.mrpack` bundles the downloadable pins and selected client overrides. The profile also uses the current Gradle builds and caches the pinned CurseForge Building Wands jar during preparation.

Use only the official Create release on 1.21.1 NeoForge. Keep Create and external asset jars out of the 26.x packs. Use official distributions only. Farmer's Delight is supported on 1.21.1 NeoForge. The Frenchies mining lamp works without a lighting mod. Use the Workbench integration matrix for supported combinations. The 1.21.11 pack is historical and targets the original combined mod.

Run the one-time 1.21.11 checkout setup from `C:\code\minecraft`.

```powershell
git -C florafauna/main worktree add --detach C:/code/minecraft/workspace/builds/playtest-profiles/florafauna-1.21.11 04f1729c0298b6aaff5e3e6839f709adced63df0
```

Keep exports with the saved settings snapshot local.

For completed edits to versioned profile tooling, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`. Keep local profiles, saves, and build artifacts out of Git.

## brine

Use [the Brine workflow](../../docs/brine.md) for the additional client package. The routine profile is 1.21.1 NeoForge. Use `-RegisteredOnly` with brine to update additional enrolled profiles such as Riverside. For a published main refresh use `./Sync-Brine.ps1 -Force` to include matching host scripts. When updating a profile from a legacy build, the updater replaces the old mod ID, verifies the new jar and saves the old one outside the mods folder. Close Minecraft to let a locked jar update. Never copy lab credentials, saves or MCP endpoints into packs.

For additional personal profiles use the [brine registration workflow](../../docs/brine.md#connect-a-personal-profile). Known brine jars in supported Modrinth and CurseForge profiles connect automatically. Check the list before adding an explicit alias. Removing an entry excludes its folder until registered again. Confirm the exact loaded client, voice key and local host. Keep unrelated pack dependencies unchanged.

---
name: minecraft-playtest-profile
description: Check add-on updates and rebuild Frenchies Playtest NeoForge modpacks for Minecraft 1.21.11, 26.1.2, and 26.3. Prepare or launch the saved 26.3 OpenGL or Vulkan profile.
---

Use PowerShell 7 and [Invoke-PlaytestProfile.ps1](scripts/Invoke-PlaytestProfile.ps1). The default game directory is the 26.3 NeoForge FloraFauna development client with Hammer and Frenchies. Pass `-GameDir` for a different instance on the same game version and loader. Use `Prepare` when the task only needs the profile files. Use `Launch` only for a check that requires the visible game or when Jeremy requests a visible session.

[26.3](addons.json), [26.1.2](addons-26.1.2.json), and [1.21.11](addons-1.21.11.json) have separate manifests with release IDs, download URLs, hashes, and required dependencies. Cached downloads can prepare a new directory offline.

- `-Action SaveSettings` snapshots the on-disk client options and supported mod configuration files after the player has saved their preferences. The local snapshot lives under `workspace/.tmp/playtest-profiles`. Server lists, saves, account data, and Xaero map tiles and waypoints stay in the original instance.
- `-Action Launch -Save 'New World'` prepares and opens the named save through the normal workspace client lock. Omit `-Save` to open the title screen. The default is Hammer, FloraFauna, and Frenchies from their main checkouts. Pass `-FrenchiesDir` for a feature checkout.
- `-Action Prepare` stages the pinned add-ons and uses the saved settings to fill missing files. It updates only the graphics backend preference in existing settings. Pass `-RestoreSettings` to overwrite preferences with the snapshot. Prepare or restore while the game is closed.
- Both actions default to `-Renderer OpenGL` with Iris, Sodium, Lithium, and Complementary Reimagined. The profile pairs Iris 1.11.7 with Sodium 0.9.3-beta.1 on NeoForge 26.3.0.101. A test with beta.3 crashed while rendering Complementary Reimagined. Sodium 0.9.3-beta.4 and the subsequent stable release declare an incompatibility with Iris 1.11.7. Review the exact combination before changing either pin. `-Renderer Vulkan` parks Iris for that run.
- `-Action CheckVersions` queries Modrinth for current project descriptions and lists compatible releases, pinned versions, and required dependencies. Use `| Format-List` for complete output. It leaves the pins alone. Review the Iris and Sodium dependency ranges before changing either pin. Building Wands uses the official 26.3 NeoForge release from CurseForge alongside Cloth Config.

Restart the development client after changing jars or graphics backends. Read the launch log to confirm the loaded mods and selected backend, since Minecraft can fall back if its preferred graphics API fails.

## Routine modpack refresh

The exports are under `C:\code\minecraft\workspace\builds\playtest-profiles`. Use the same profile script for checks and refreshes.

```powershell
$profileScript = 'C:\code\minecraft\workspace\skills\minecraft-playtest-profile\scripts\Invoke-PlaytestProfile.ps1'
& $profileScript -Action CheckVersions -ChangesOnly
& $profileScript -Action Refresh -PackVersion 1.0.3
& $profileScript -Action Refresh -MinecraftVersion 26.1.2 -PackVersion 1.0.0 `
    -FrenchiesDir C:\code\minecraft\frenchies\worktrees\furniture-client-id
& $profileScript -Action Refresh -MinecraftVersion 1.21.11 -PackVersion 1.0.0
```

- A changes-only check reports new Modrinth candidates and omits exact pins and previously reviewed candidates. An empty result means the check found no new Modrinth candidates. Check Building Wands on CurseForge when reviewing a new release.
- Refresh runs FloraFauna's `runData` before building its jar in a separate Gradle invocation. It builds the other selected checkouts, verifies pinned downloads, and replaces the exports. Use the checkout overrides `-CoreDir`, `-HammerDir`, and `-FrenchiesDir` as needed. Keep using the validated feature checkout for a fix packaged ahead of main. After `-SkipBuild`, export still checks for representative generated FloraFauna models and blockstates on 26.1.2 and 26.3.
- 26.3 defaults to the three main checkouts, uses Java 25, and exports OpenGL and Vulkan with the local settings snapshot. To update its installed OpenGL profile, close the game and pass `-InstalledProfile <profile-directory>` with the previous pack's output directory. The refresh compares managed jars to the previous export, keeps a backup, and preserves saves and settings.
- 26.1.2 uses Java 25. It builds `:26.1.2-neoforge:jar` in the FloraFauna and Hammer `worktrees/26.1` checkouts. It builds `:26.1-neoforge:jar` for Frenchies, whose metadata supports 26.1.2. For the furniture client initialization fix, use `-FrenchiesDir C:\code\minecraft\frenchies\worktrees\furniture-client-id` until the fix reaches the default checkout.
- 1.21.11 uses Java 21 and the historical FloraFauna checkout at `workspace/builds/playtest-profiles/florafauna-1.21.11`. Its jar contains the original Frenchies and Hammer content. Refresh generates resources and builds the combined jar. Set up the checkout once using the command below or pass an existing checkout with `-CoreDir`.
- 1.21.11 and 26.1.2 each export one OpenGL pack with fresh client defaults. Complementary Reimagined is included and can be enabled in Iris after import. Use `-MinecraftVersion` with `CheckVersions`, or with `Prepare -GameDir <directory>` to stage the selected add-ons.
- Run the routine check or refresh directly, or delegate execution and concise reporting to GPT-6 Luna at low reasoning. Escalate routine pin or compatibility edits to GPT-6.2 Sol at low or medium reasoning. Use GPT-6.2 Astra at medium or high reasoning for difficult conflicts or regressions. A candidate is a release to review. Before changing pins, inspect loader and dependency ranges and run the relevant compatibility check. Check shaders in a disposable client when changing the Iris or Sodium pair.

A Modrinth `.mrpack` bundles the downloadable pins and selected client overrides. The profile also uses the current Gradle builds and caches the pinned CurseForge Building Wands jar during preparation.

Run the one-time 1.21.11 checkout setup from `C:\code\minecraft`.

```powershell
git -C florafauna/main worktree add --detach C:/code/minecraft/workspace/builds/playtest-profiles/florafauna-1.21.11 04f1729c0298b6aaff5e3e6839f709adced63df0
```

Keep the 26.3 exports local when they contain saved settings.

For completed edits to versioned profile tooling, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`. Keep local profiles, saves, and build artifacts out of Git.

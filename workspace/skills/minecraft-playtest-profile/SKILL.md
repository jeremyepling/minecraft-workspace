---
name: minecraft-playtest-profile
description: Check or update the Frenchies Playtest 26.3 NeoForge modpack, rebuild both local exports, or prepare and launch the reusable OpenGL or Vulkan profile.
---

Use PowerShell 7 and [Invoke-PlaytestProfile.ps1](scripts/Invoke-PlaytestProfile.ps1). The default game directory is the 26.3 NeoForge FloraFauna development client with Hammer and Frenchies. Pass `-GameDir` for a different instance on the same game version and loader. Use `Prepare` when the task only needs the profile files. Use `Launch` only for a check that requires the visible game or when Jeremy requests a visible session.

[addons.json](addons.json) pins the Modrinth release IDs, download URLs, SHA-512 hashes, and required dependencies. Cached downloads can prepare a new directory offline.

- `-Action SaveSettings` snapshots the on-disk client options and supported mod configuration files after the player has saved their preferences. The local snapshot lives under `workspace/.tmp/playtest-profiles`. Server lists, saves, account data, and Xaero map tiles and waypoints stay in the original instance.
- `-Action Launch -Save 'New World'` prepares and opens the named save through the normal workspace client lock. Omit `-Save` to open the title screen. The default is Hammer, FloraFauna, and Frenchies from their main checkouts. Pass `-FrenchiesDir` for a feature checkout.
- `-Action Prepare` stages the pinned add-ons and uses the saved settings to fill missing files. It updates only the graphics backend preference in existing settings. Pass `-RestoreSettings` to overwrite preferences with the snapshot. Prepare or restore while the game is closed.
- Both actions default to `-Renderer OpenGL` with Iris, Sodium, Lithium, and Complementary Reimagined. The profile pairs Iris 1.11.7 with Sodium 0.9.3-beta.1 on NeoForge 26.3.0.101. A test with beta.3 crashed while rendering Complementary Reimagined. Sodium 0.9.3-beta.4 and the subsequent stable release declare an incompatibility with Iris 1.11.7. Review the exact combination before changing either pin. `-Renderer Vulkan` parks Iris for that run.
- `-Action CheckVersions` queries Modrinth for current project descriptions and lists compatible releases, pinned versions, and required dependencies. Use `| Format-List` for complete output. It leaves the pins alone. Review the Iris and Sodium dependency ranges before changing either pin. Building Wands uses the official 26.3 NeoForge release from CurseForge alongside Cloth Config.

The manifest is for Minecraft 26.3 NeoForge. Resolve and test a separate set of compatible pins before preparing a later version or another loader. Restart the development client after changing jars or graphics backends. Read the launch log to confirm the loaded mods and selected backend, since Minecraft can fall back if its preferred graphics API fails.

## Routine modpack refresh

The exports are under `C:\code\minecraft\workspace\builds\playtest-profiles`. Use the same profile script for checks and refreshes.

```powershell
$profileScript = 'C:\code\minecraft\workspace\skills\minecraft-playtest-profile\scripts\Invoke-PlaytestProfile.ps1'
& $profileScript -Action CheckVersions -ChangesOnly
& $profileScript -Action Refresh -PackVersion 1.0.3
```

- A changes-only check reports new Modrinth candidates and omits exact pins and previously reviewed candidates. An empty result means the check found no new Modrinth candidates. Check Building Wands on CurseForge when reviewing a new release.
- Refresh builds the three selected clean checkouts with their Gradle wrappers, verifies pinned downloads, and replaces both exports together. Use Java 25 for builds. Use `-CoreDir`, `-HammerDir`, or `-FrenchiesDir` to select a different checkout. Keep using the validated feature checkout for a fix packaged ahead of main. Pass `-SkipBuild` only when the requested jars have already been built.
- To update the installed OpenGL profile in the same command, close the game and pass `-InstalledProfile <profile-directory>`. It reconciles managed jars against the previous OpenGL export and keeps a backup. Use the default output directory or the actual prior export directory for that profile. Refresh leaves saves and settings in place. Without `-InstalledProfile`, refresh only replaces the exports.
- Run the routine check or refresh directly, or delegate execution and concise reporting to GPT-6 Luna at low reasoning. Escalate routine pin or compatibility edits to GPT-6.2 Sol at low or medium reasoning. Use GPT-6.2 Astra at medium or high reasoning for difficult conflicts or regressions. A candidate is a release to review. Before changing pins, inspect loader and dependency ranges and run the relevant compatibility check. Check shaders in a disposable client when changing the Iris or Sodium pair.

A Modrinth `.mrpack` bundles the downloadable pins and selected client overrides. The profile also uses the current Gradle builds and caches the pinned CurseForge Building Wands jar during preparation.

Use `python -B scripts/export_mrpack.py <output.mrpack> --pack-version 1.0.0` from this skill folder after preparing the profile and building the 26.3 NeoForge jars. FloraFauna, Hammer, and Frenchies use `<mod-id>-<minecraft-version>-<loader>-<mod-version>.jar`. The exporter reads each checkout's `mod_version` and selects that exact jar. It defaults to the three main checkouts and accepts `--core-dir`, `--hammer-dir`, and `--frenchies-dir` for feature builds. The export contains the pinned Modrinth downloads, the four local mod jars, and saved client settings. It uses OpenGL with Iris by default. Use `--renderer vulkan` to export a pack with Iris parked. Keep this pack local if it contains your settings.

For completed edits to versioned profile tooling, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`. Keep local profiles, saves, and build artifacts out of Git.

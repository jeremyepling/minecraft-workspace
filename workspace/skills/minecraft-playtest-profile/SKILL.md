---
name: minecraft-playtest-profile
description: Launch or prepare the reusable Minecraft 26.3 NeoForge playtest profile on this PC, with OpenGL and Iris shaders by default, pinned add-ons, and saved client preferences.
---

Use PowerShell 7 and [Invoke-PlaytestProfile.ps1](scripts/Invoke-PlaytestProfile.ps1). The default game directory is the 26.3 NeoForge FloraFauna development client with Hammer and Frenchies. Pass `-GameDir` for a different instance on the same game version and loader. Use `Prepare` when the task only needs the profile files. Use `Launch` only for a check that requires the visible game or when Jeremy requests a visible session.

[addons.json](addons.json) pins the Modrinth release IDs, download URLs, SHA-512 hashes, and required dependencies. Cached downloads can prepare a new directory offline.

- `-Action SaveSettings` snapshots the on-disk client options and supported mod configuration files after the player has saved their preferences. The local snapshot lives under `workspace/.tmp/playtest-profiles`. Server lists, saves, account data, and Xaero map tiles and waypoints stay in the original instance.
- `-Action Launch -Save 'New World'` prepares and opens the named save through the normal workspace client lock. Omit `-Save` to open the title screen. The default is Hammer, FloraFauna, and Frenchies from their main checkouts. Pass `-FrenchiesDir` for a feature checkout.
- `-Action Prepare` stages the pinned add-ons and uses the saved settings to fill missing files. It updates only the graphics backend preference in existing settings. Pass `-RestoreSettings` to overwrite preferences with the snapshot. Prepare or restore while the game is closed.
- Both actions default to `-Renderer OpenGL` with Iris, Sodium, Lithium, and Complementary Reimagined. The profile pins Sodium 0.9.3-beta.1 because it removes the mixin that crashes on NeoForge 26.3.0.101 and satisfies the NeoForge Iris jar's declared Sodium range. Modrinth's Iris listing pairs it with Sodium 0.9.2. Review the exact combination before changing either pin. `-Renderer Vulkan` parks Iris for that run.
- `-Action CheckVersions` queries Modrinth for current project descriptions and lists compatible releases, pinned versions, and required dependencies. Use `| Format-List` for complete output. It leaves the pins alone. Review the Iris release's exact Sodium dependency before changing the pair. Building Wands uses the local 26.3 NeoForge release tested in the workspace with Cloth Config.

The manifest is for Minecraft 26.3 NeoForge. Resolve and test a separate set of compatible pins before preparing a later version or another loader. Restart the development client after changing jars or graphics backends. Read the launch log to confirm the loaded mods and selected backend, since Minecraft can fall back if its preferred graphics API fails.

A Modrinth `.mrpack` is useful for sharing downloadable pinned mods and selected client overrides between launchers. This local profile also depends on the current Gradle builds and the local Building Wands jar, so the manifest and script preserve the developer workflow independently of any exported modpack.

Use `python -B scripts/export_mrpack.py <output.mrpack> --pack-version 1.0.0` from this skill folder after preparing the profile and building the 26.3 NeoForge jars. FloraFauna, Hammer, and Frenchies use `<mod-id>-<minecraft-version>-<loader>-<mod-version>.jar`. The exporter reads each checkout's `mod_version` and selects that exact jar. It defaults to the three main checkouts and accepts `--core-dir`, `--hammer-dir`, and `--frenchies-dir` for feature builds. The export contains the pinned Modrinth downloads, the four local mod jars, and saved client settings. It uses OpenGL with Iris by default. Use `--renderer vulkan` to export a pack with Iris parked. Keep this pack local if it contains your settings.

For completed edits to versioned profile tooling, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`. Keep local profiles, saves, and build artifacts out of Git.

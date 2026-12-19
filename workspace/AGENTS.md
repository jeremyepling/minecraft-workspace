Read C:\code\minecraft\AGENTS.md for the shared project layout, parallel feature work, checks, and the requirement to push completed feature branches.

## Cross-repository context

Use [Field Day test worlds](docs/test-worlds.md) for manual and save-based scripted checks of Frenchies, Hammer, Builder's Workshop and FloraFauna. Start each run from a fresh copy matching the exact Minecraft version, loader and loaded providers. Build missing baselines with [field_day.py](tools/playtest/field_day.py) and the shared recipe and owning mod's adapter. Keep recipes and checks current, preserve the baseline and leave generated saves outside Git. Keep isolated GameTests where required.

Read the [architecture map](ARCHITECTURE.md). For shared changes use [minecraft-ecosystem](skills/minecraft-ecosystem/SKILL.md) to find affected projects and [minecraft-architecture](skills/minecraft-architecture/SKILL.md) for design decisions. Keep [the registry](ecosystem.json), both sides of a contract and its tests together. Use minecraft_ecosystem_reviewer for a requested cross-repository architecture review. Follow [the evidence workflow](docs/testing.md) for revision-specific checks.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Edit this guide, shared skills, agent definitions, worktree templates and tools in [the workspace configuration checkout](../workspace-config/README.md). Run its installer with `-InstallCodex` to update the runtime files and Codex copies. Use `-Check -InstallCodex` to verify the installation, then commit and publish the source changes.

For changes shared by Hammer, Builder's Workshop, FloraFauna and Frenchies, follow the [Minecraft Toolkit workflow](skills/minecraft-toolkit/SKILL.md). Each consumer pins its own toolkit revision. Keep shared Java code in `minecraft-toolkit` and coordination scripts here.

After focused checks and feature publication for a standalone mod, run `./Build-PlaytestMod.ps1 builders-workshop -MergeFrom feature/example` from the installed workspace with the actual mod and branch. This fast-forwards clean main, increments the patch locally for shipped changes and builds and installs 26.3 Fabric. Push main with the patch in the same push, then verify the remote. For a retry after the merge, omit `-MergeFrom`. Relay an optional wider-test reminder once when printed. Only expand on request. After a successful requested multi-version gameplay pass, run `python -B ../../workspace/tools/versioning/bump_patch.py --record-wide-check` from the mod's main checkout.

Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request. See [main builds and exports](docs/release-management.md).

Keep playtests headless by default. For a check that requires the visible Minecraft 26.3 NeoForge client, use the [playtest profile workflow](skills/minecraft-playtest-profile/SKILL.md) when the saved settings and add-ons are relevant. Apply the profile before launching and save updated preferences after the player's instance writes them to disk.

For local builds of FloraFauna, Hammer, Frenchies and Builder's Workshop on `main` and Building Wands on `playtest`, use `./Build-PlaytestMod.ps1 all` or give one mod name. Use 26.3 Fabric for standalone main and feature builds. Request all installed profiles explicitly with `-AllProfiles`. Building Wands stays on 26.1.2. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies, Builder's Workshop and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build. An ordinary Gradle build from those checkouts already performs this handoff.

Use **26.3 Fabric** as the single local target for the four standalone mods. Run the smallest relevant check, such as a filtered :26.3-fabric:test or one matching scenario. Leave the full matrix to background CI. Expand only for a requested target or wider pass. If a fixture is unavailable on this target, state the gap and use the closest focused 26.3 Fabric check. Follow the [profile skill](skills/minecraft-playtest-profile/SKILL.md) for handoffs.

For image-to-Minecraft work, follow the [Image Reconstruction agent guide](../minecraft-image-reconstruction/AGENTS.md). It links to the offline runners and fixture restoration instructions.

For building palettes from reference images, start with `tools/block-palette/Run-Palette.ps1` and its README. Use the cached versioned atlas and ranked samples, then make one build pass and compare one same-camera screenshot unless the user asks for further iteration.

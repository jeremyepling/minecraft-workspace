Read C:\code\minecraft\AGENTS.md for the shared project layout, parallel feature work, checks, and publishing verified changes.

Use [Workbench](docs/workbench.md#features) to look up earlier feature decisions and test history. The parent chat records concrete standalone goals from conversation, including planned work before checkout creation. Reuse the mod and branch for remaining tasks, decisions and completion. Use `python -B tools/workbench.py track` from the installed workspace. Reserve `--ask` for Jeremy and clear it with `--resolved` when answered. Verify the dashboard refreshed for handoff. Historical reports alone cannot establish current coverage.

Check submission parityId before starting another build. Keep new review and verification tied to the submission. Use [Efficiency](docs/workbench.md#factory-efficiency) for repeated builds, inconsistent outcomes and measured costs. When Maintenance offers a confirmed sequence, [promote the case](docs/regression-cases.md) in the workspace configuration feature checkout, verify the fixed replay and install its tracked data. Keep gameplay assertions in the owning mod.

Ownership hints are advisory. Use minecraft_ecosystem_reviewer for actual cross-project design questions. Workflow verification uses automatic receipts. Require independent review for high-risk changes and releases. See [feature handoffs](docs/workbench.md#feature-handoffs).

Use the installed launcher for local JVM checks. Keep background tests silent. Verify `Minecraft playtest: all sound muted` for hidden clients. Visible tests mute music and silence all game audio when minimized or unfocused. Follow [modpack memory planning](docs/workbench.md#modpack-memory) for official releases, disposable packs and paired client/server tests. A private game directory still shares this PC's memory.

## Cross-repository context

For standalone release preparation use [release readiness](skills/minecraft-release-readiness/SKILL.md) and [release marketing](skills/minecraft-release-marketing/SKILL.md). Inspect scheduled results before dispatching overlapping checks. The installed CLI provides the same reports if the current chat has an older MCP tool list.

Use `minecraft_maintenance` or `python -B tools/workbench.py maintenance` for [recommended checks](docs/workbench.md#maintenance). For ownership across a server restart use the [two-player fixtures](docs/two-player.md). Keep each station independent. Use [reviewed reference captures and station benchmarks](docs/workbench.md#regression-baselines) for visual and performance changes. Repeat a performance alert under matched conditions before attributing it to a code change.

Inspect the Workbench Coverage view or `minecraft_status` before reusing check results. Use [independent persistence checks](docs/workbench.md#save-and-multiplayer-checks) for 26.3 Fabric Hammer mode and charge, Block & Brush Paintbrush presets and FloraFauna Storage Anchor links. Keep Frenchies multiplayer checks separate. A zero-player storage check leaves the owning gameplay and multiplayer paths unverified.

For multi-agent features, use [feature handoffs](docs/workbench.md#feature-handoffs) to pin review and verification to a committed revision. Search [engineering knowledge](docs/workbench.md#engineering-knowledge) for prior decisions, then record verified lessons with a source ID. Use [the restart runner](docs/workbench.md#save-and-multiplayer-checks) for Frenchies Field Day endurance and [matched comparisons](docs/workbench.md#visual-and-performance-comparisons) for saved captures and server timings.

For Hammer gestures, Frenchies pickup retries, FloraFauna transaction rollback or interrupted Paintbrush requests use [sequence exploration](docs/workbench.md#sequence-exploration). Keep the first failure, replay the reduced actions against a control and give new confirmed regressions to the owning mod's scenario author. Report isolated Java checks, [two-player GameTests](docs/workbench.md#two-player-gametests) and server restarts separately.

Use [failure triage and regression planning](docs/workbench.md#failure-triage) for failed checks and test selection. Prefer a standalone world per scenario. For integrations specify the needed stations separately from the loaded mods.

For batches of independent standalone parity checks and reusable jar or Field Day preparation, use the [Workbench queue](docs/workbench.md#scheduling-checks) from the installed workspace. Inspect pending work before draining the shared queue, use the assigned branch and scope, and keep direct gameplay launches in their protected runners. Review failed or interrupted attempts before retrying.

Use [Field Day test worlds](docs/test-worlds.md) for manual and save-based scripted checks of Frenchies, Hammer, Block & Brush and FloraFauna. Start each run from a fresh copy matching the exact Minecraft version, loader and loaded providers. Build missing baselines with [field_day.py](tools/playtest/field_day.py) and the shared recipe and owning mod's adapter. Keep recipes and checks current, preserve the baseline and leave generated saves outside Git. Keep isolated GameTests where required.

Read the [architecture map](ARCHITECTURE.md). For shared changes use [minecraft-ecosystem](skills/minecraft-ecosystem/SKILL.md) to find affected projects and [minecraft-architecture](skills/minecraft-architecture/SKILL.md) for design decisions. Keep [the registry](ecosystem.json), both sides of a contract and its tests together. Use minecraft_ecosystem_reviewer for a requested cross-repository architecture review. Follow [the evidence workflow](docs/testing.md) for revision-specific checks.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Edit this guide, shared skills, agent definitions, worktree templates and tools in [the workspace configuration checkout](../workspace-config/README.md). Run its installer with `-InstallCodex` to update the runtime files and Codex copies. Use `-Check -InstallCodex` to verify the installation, then commit and publish the source changes.

For changes shared by Hammer, Block & Brush, FloraFauna and Frenchies, follow the [Minecraft Toolkit workflow](skills/minecraft-toolkit/SKILL.md). Each consumer pins its own toolkit revision. Keep shared Java code in `minecraft-toolkit` and coordination scripts here.

For the four standalone mods, carry the agreed scope across follow-ups and include it in worker briefs. An explicit experiment or preview stays on the feature branch with focused 26.3 Fabric checks. A completed change destined for main requires the full port and verification pass. A test or comparison alone authorizes no release. If both outcomes are plausible, the coordinator asks once, “Should I keep iterating on 26.3 Fabric or port this across all supported versions and both loaders for release?” Continue shared implementation and focused checks while awaiting the answer. Defer wider runs and publication until the scope is clear.

After the full version checks for a standalone mod, run `./Build-PlaytestMod.ps1 builders-workshop -MergeFrom feature/example` from the installed workspace with the actual mod and branch. This fast-forwards clean main, increments the patch locally for shipped changes and builds and installs 26.3 Fabric. Push main with the patch in the same push, then verify the remote. For a retry after the merge, omit `-MergeFrom`. Relay an optional wider-test reminder once when printed. That reminder covers additional gameplay suites beyond the checks required for the changed feature. After a successful requested multi-version gameplay pass, run `python -B ../../workspace/tools/versioning/bump_patch.py --record-wide-check` from the mod's main checkout.

Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request. See [main builds and exports](docs/release-management.md).

Keep playtests headless by default. For a check that requires the visible Minecraft 26.3 NeoForge client, use the [playtest profile workflow](skills/minecraft-playtest-profile/SKILL.md) when the saved settings and add-ons are relevant. Apply the profile before launching and save updated preferences after the player's instance writes them to disk.

For local builds of FloraFauna, Hammer, Frenchies and Block & Brush on `main` and Building Wands on `playtest`, use `./Build-PlaytestMod.ps1 all` or give one mod name. Use 26.3 Fabric for standalone main and feature builds. Request all installed profiles explicitly with `-AllProfiles`. Building Wands stays on 26.1.2. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies, Block & Brush and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build. An ordinary Gradle build from those checkouts already performs this handoff.

Use **26.3 Fabric** for fast integration. Run a focused test or use `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Iterate` for a single-target build. Every standalone mod feature, control, UI change and fix must ship on every supported Minecraft version and both loaders. Keep behavior and regression cases shared. Isolate API, data format and optional provider differences in adapters. Before merging a feature, run `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Full` from the workspace for each affected mod. Verify the changed gameplay path on applicable targets and report missing fixtures separately. A successful build alone does not verify gameplay. Follow the [profile skill](skills/minecraft-playtest-profile/SKILL.md) for handoffs.

For image-to-Minecraft work, follow the [Image Reconstruction agent guide](../minecraft-image-reconstruction/AGENTS.md). It links to the offline runners and fixture restoration instructions.

For building palettes from reference images, start with `tools/block-palette/Run-Palette.ps1` and its README. Use the cached versioned atlas and ranked samples, then make one build pass and compare one same-camera screenshot unless the user asks for further iteration.

For standalone changes use Workbench `integration-change` to select affected shared checks. Run the full four-mod matrix for explicit requests and release preparation. Keep focused gameplay and standalone parity coverage. Workbench isolates combined clients in temporary detached worktrees. Preserve the checkout guards and keep dependent save and reload phases ordered.

## Brine test packs

The [Riverside update watcher](docs/decisions/015-riverside-updates.md) handles new published Hammer, Block & Brush, Frenchies and FloraFauna versions independently. For a scheduled Riverside handoff, follow the [verification procedure](docs/riverside-agent.md). Keep ordinary Gradle installs scoped to the requested playtest targets.

Use the [Brine handoff](docs/brine.md) for the extra client-only project. Brine owns its pack version, voice host and client adapters. Workbench owns verified main deployment, the three standard Modrinth profiles and registered personal profiles including Riverside. Preserve other mods, settings and saves.

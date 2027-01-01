---
name: minecraft-version-parity
description: Choose focused Minecraft iteration or full version and loader parity, port a feature and its regression, or compare existing targets.
---

For the four standalone mods, carry the agreed scope across follow-ups and include it in worker briefs. An explicit experiment or preview stays on the feature branch with focused 1.21.1 NeoForge checks. A completed change destined for main requires the full port and verification pass. A test or comparison alone authorizes no release. If both outcomes are plausible, the coordinator asks once, “Should I keep iterating on 1.21.1 NeoForge or port this across all supported versions and both loaders for release?” Continue shared implementation and focused checks while awaiting the answer. Defer wider runs and publication until the scope is clear.

For a full port, reuse the feature worktree and carry the accepted player behavior and regression case to all supported targets. Assign one owner to each check. Only the publishing owner merges a completed change. See the [scope examples](../../docs/testing.md#choosing-a-check).

Build Field Day separately for each target from its version-specific recipe. Compare equivalent stations on fresh copies without upgrading or downgrading saves. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Identify the source change, destination revision, loader and player-visible acceptance case. Use the source diff and its follow-up fixes to identify the behavior, including failure paths. Inspect the destination implementation and tests first. A matching commit subject alone does not establish parity.

Hammer, Frenchies, Block & Brush and FloraFauna build 1.21.1, 26.1.2, 26.3 and 26.4.1 from shared Stonecutter sources on main. Keep only the latest fully released patch per modern Minecraft line in builds. Preserve the legacy 1.21.1 pin. Follow minecraft-release-maintenance for the one-month cleanup. Keep gameplay and UI shared, with target-specific adaptations for game, loader and provider APIs and data formats. For other mods, derive the supported combinations from the assigned checkout. Follow its wrapper, mappings and loader conventions. Preserve destination-only fixes and put shared behavior in the existing shared implementation where possible.

When consolidating version branches, inventory features in both directions. Compare the legacy revisions with each generated target, including recipes and advancements, controls and menus, optional provider slots, and registered test cases. A shared source file can still exclude a feature through a conditional. Trace each difference to a compatibility requirement, an intentional replacement, or a missing port before reconciling the Git histories. For version-support questions, distinguish current build targets from historical branches or commits and identify the repository that owned the feature at the time.

For a comparison request, report behavioral differences with evidence from both revisions. For a port, edit the assigned destination feature worktree and carry over the regression case, adapting fixtures to the destination's timing, chunk loading or APIs as needed. A backport should accept existing destination saves or items when the feature reads them.

Use **1.21.1 NeoForge** for fast integration. Run a focused test or use `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Iterate` for a single-target build. Every standalone mod feature, control, UI change and fix must ship on every supported Minecraft version and both loaders. Keep behavior and regression cases shared. Isolate API, data format and optional provider differences in adapters. Before merging a feature, run `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Full` from the workspace for each affected mod. Use [the merge preview](../../docs/verified-delivery.md) to select gameplay targets and report optional fixture gaps. A successful build alone does not verify gameplay. If parity depends on in-game behavior, give the coordinator the fixture, expected outcome and affected targets for the designated gameplay check. Report the two revisions, deliberate differences and what each check actually established.

For a completed implementation or backport, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md` and verify the integrated remote commit if you own publishing. A separate feature push is optional.

For a cross-mod change use [minecraft-ecosystem](../minecraft-ecosystem/SKILL.md) to check consumers and scenario coverage. The full FloraFauna development set includes Hammer, Frenchies and Block & Brush.

## brine client

Use the registered brine checkout or its assigned worktree and workspace/docs/brine.md. Invoke-MinecraftParity.ps1 runs shared Node tests and pack-client builds on the selected targets. Use a matching private host and disposable singleplayer client for gameplay. Keep the 26.3 Fabric lab separate. Field Day, integrated mod suites and toolkit pins apply to the gameplay mods.

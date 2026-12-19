---
name: minecraft-version-parity
description: Port or compare an existing Minecraft feature or fix across supported targets, including its regression case and target-specific behavior.
---

Build Field Day separately for each target from its version-specific recipe. Compare equivalent stations on fresh copies without upgrading or downgrading saves. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Identify the source change, destination revision, loader and player-visible acceptance case. Use the source diff and its follow-up fixes to identify the behavior, including failure paths. Inspect the destination implementation and tests first. A matching commit subject alone does not establish parity.

Hammer, Frenchies, Builder’s Workshop and FloraFauna build 1.21.1, 26.1.2, 26.3, 26.4 and 26.4.1 from shared Stonecutter sources on main. Keep gameplay and UI shared, with target-specific adaptations for game, loader and provider APIs and data formats. For other mods, derive the supported combinations from the assigned checkout. Follow its wrapper, mappings and loader conventions. Preserve destination-only fixes and put shared behavior in the existing shared implementation where possible.

When consolidating version branches, inventory features in both directions. Compare the legacy revisions with each generated target, including recipes and advancements, controls and menus, optional provider slots, and registered test cases. A shared source file can still exclude a feature through a conditional. Trace each difference to a compatibility requirement, an intentional replacement, or a missing port before reconciling the Git histories. For version-support questions, distinguish current build targets from historical branches or commits and identify the repository that owned the feature at the time.

For a comparison request, report behavioral differences with evidence from both revisions. For a port, edit the assigned destination feature worktree and carry over the regression case, adapting fixtures to the destination's timing, chunk loading or APIs as needed. A backport should accept existing destination saves or items when the feature reads them.

Use **26.3 Fabric** for fast integration. Every standalone mod feature, control, UI change and fix must ship on every supported Minecraft version and both loaders. Keep behavior and regression cases shared. Isolate API, data format and optional provider differences in adapters. Before merging a feature, run `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout>` from the workspace for each affected mod. Verify the changed gameplay path on applicable targets and report missing fixtures separately. A successful build alone does not verify gameplay. If parity depends on in-game behavior, give the coordinator the fixture, expected outcome and affected targets for the designated gameplay check. Report the two revisions, deliberate differences and what each check actually established.

For a completed implementation or backport, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md` and verify the feature-branch push if you own publishing.

For a cross-mod change use [minecraft-ecosystem](../minecraft-ecosystem/SKILL.md) to check consumers and scenario coverage. The full FloraFauna development set includes Hammer, Frenchies and Builder’s Workshop.

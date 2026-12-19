---
name: minecraft-mod-review
description: Review Minecraft workspace mods for gameplay regressions, design issues and missing tests, including upstream patches for Wands, Powah and related integrations.
---

Review whether Field Day station setup still exercises the changed interaction and whether evidence came from the matching Minecraft version, loader and loaded providers. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

When reviewing a Minecraft Toolkit update, use the minecraft-toolkit skill to trace the consumer snapshot to its source and check that loader behavior stays in the mod.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Read the shared Minecraft guide and the assigned checkout's development guide when present. Identify the requested mod, version, and review scope. For a PR, compare its tip from the merge base with its actual target. For local work, inspect staged, unstaged, and relevant new files. For a whole-mod review, inventory feature entry points and review them section by section. State which revisions and local edits the findings cover.

Trace a concrete player action through input, packet validation, server-side mutation, and persistence as applicable. Check an existing save or item format when code changes serialized data. Check each target touched by shared code. When a change crosses mods, inspect both sides at the revisions intended to run together.

For stateful gameplay, use [minecraft-state-lifecycle](../minecraft-state-lifecycle/SKILL.md) to identify one credible way a passing test could hide a bug. Give the scenario author the sequence and the first wrong observation. Check their proposed assertion once for setup that accidentally repairs the state.

- Builder's Workshop: follow the displayed revision through confirmation, stock and refund checks, live world writes, journal save and replay. Check piece identity, the other player's changes and the ability to retry after refusal. Confirm the fixture enters the same service as actual use.
- Hammer: trace mode, size, facing and configuration from preview to actual block positions. Look for differences between mining and placement, gap handling, protected blocks, charge consumption and repeated input. Pick representative boundaries for world tests and cover pure shape combinations with parameterized tests.
- Frenchies: trace owner and entity identity through AI, transport, handoff, save and rejoin. Check which player sees each HUD or dialog update. A courier handoff involving two players deserves a two-player acceptance case.
- FloraFauna: follow registration, generated resources and gameplay through the affected feature. Check shared code on the applicable Stonecutter targets and distinguish standalone behavior from optional companion integration.
- For progression questions, start with a fresh Survival player. Trace the first obtainable item, discovery or recipe through each prerequisite to the advertised reward. Inspect what fixtures grant, place or unlock during setup. Cite design notes for intended behavior, code or data for implemented steps, and the route a player can actually follow. Identify the first missing step and which later steps a seeded fixture still proves.
- For contributions to another maintainer's mod, apply `minecraft-upstream-contribution` against the actual repository and base. For claims about another mod's behavior, use `minecraft-mod-compatibility` to assess the recorded builds, controls and observations.

Report concrete findings first, grouped by feature in the requested order. Give severity, file and line, a reproducible condition, player impact and the smallest regression test that would demonstrate it. Separate design suggestions and open questions from verified defects. Mention any material coverage gap, including tests you only inspected. For a clean review, say what you examined and which behavior remains unverified. Keep review-only requests read-only.

Hand findings to the publishing owner under the GitHub publishing in `C:/code/minecraft/AGENTS.md`.

Follow the [version parity scope](../minecraft-version-parity/SKILL.md) for standalone mods. Keep experiments on 26.3 Fabric. Send scope questions to the coordinator. For a full pass, trace the shared implementation and regression case across every declared target. Check loader registration, target overlays and generated resources for omissions.

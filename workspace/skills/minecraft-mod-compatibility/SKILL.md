---
name: minecraft-mod-compatibility
description: Reproduce and verify gameplay interactions between Minecraft mods on specific game, loader, and provider releases. Use for optional integrations, cross-mod bug reports, or a requested compatibility matrix.
---

Never run a third-party modpack test unless Jeremy explicitly requests it, including during release preparation. Only then use -ThirdPartyPackRequested with the guarded launcher.

For Riverside pack compatibility or a disputed installation, the coordinator assigns `minecraft_riverside_integration` the relevant pinned evidence. Reuse the batch review and combined run. Leave ordinary standalone compatibility checks with their existing owner.

For the four standalone mods follow [Workbench integration checks](C:/code/minecraft/workspace/docs/workbench.md#integration-checks). Keep the standalone build installable on every target. Use only compatible official distributions. Skip unavailable integrations and hide their features. When an official provider is available, confirm its features are absent before installation and appear on the next launch with the same standalone build. Keep recovery available for player items.

For third-party test packs, follow [test pack retention](C:/code/minecraft/workspace/docs/workbench.md#third-party-test-packs). Use a disposable copy of the exact cached version without downloads or updates. Report missing files and skip that check. Preserve every baseline. Only check for newer releases during release prep.

Before deciding support, check official pack guidance, manifest RAM and server launch files for the exact release. Record sources and heap settings in the tracked configuration. Use the installed Invoke-MinecraftCheck.ps1 for each workload, even an isolated run. For modpacks follow [Workbench memory planning](C:/code/minecraft/workspace/docs/workbench.md#modpack-memory). Use -Modpack with the original client ZIP and -PackMode client, server or pair. Reserve the whole pair before either JVM. Wait for capacity, verify actual heaps and shut down cleanly.

For a modpack, use its published server distribution when available and copy the client overrides, scripts, data packs and configuration along with the manifest files. Start with the original distribution, then add the matching mod on both sides. On failure, compare the same setup without the mod. Record any server exclusions and any test-only helper that changes startup. Distinguish a dedicated login from a local world, and a login from a gameplay assertion. Explain whose installation needs a change only when the control supports that conclusion.

For Field Day comparisons, use separate fresh copies of the same matching baseline for stock and patched runs. Check actual provider IDs and versions against the recipe before counting a station as covered. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

For mods embedding Minecraft Toolkit, compare each pinned revision and inspect the packaged private namespaces. Use the minecraft-toolkit skill. Independently pinned versions are supported.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Start with the reported combination and the smallest observable interaction. Identify the Minecraft and loader versions, both mod builds, and any configuration, player permissions, or world state the case depends on. Confirm the server or client actually loaded those builds. A compile-only API, a mock receiver, or an installed jar that failed to load does not exercise the integration.

Use the real entry point that could fail. For a claim integration, a non-op owner editing inside and a guest editing outside establish positive controls for the denied guest action inside. For an item or energy cable, measure what reaches the destination through the actual cable. For equipment slots, equip and remove the item through the provider's slot. Pick controls relevant to the reported behavior.

For a regression, run the same fixture on the stock and patched builds when available. Keep the other mod, configuration and starting world state fixed. Record what each side sent, accepted or displayed as applicable, then trace the first incorrect result to the responsible mod before choosing the patch repository. If stock cannot be reproduced or a stand-in was used, name the missing observation. Use `minecraft-item-custody` for changes to stack ownership or components.

Expand to additional releases or loaders when the request or affected code warrants it. Record one result per tested combination with build identifiers, action, expected and observed outcome, and evidence. Distinguish a passing assertion, a gameplay failure, a startup failure, an unavailable compatible artifact and an untested combination. Use a headless server test when it can establish the result. When the claim requires client input, rendering or a client dependency, follow the client selection guidance in `minecraft-mod-playtest` and use a game window or Windows input only when the check requires it.

For the existing Wands claim matrix, start with `C:/code/minecraft/workspace/claim-gameplay/verification.html` and the matching fixture under that directory. Use the assigned checkout's wrapper and runner for other mods. Give the verifying playtester the case and compare results in player-facing units, such as “stock delivered 0 of 2 items” and “patched delivered 2 of 2.”

For completed compatibility fixes or fixture changes, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`. Hand verification-only results to the publishing owner.

For a cross-mod change use [minecraft-ecosystem](../minecraft-ecosystem/SKILL.md) to check consumers and scenario coverage. The full FloraFauna development set includes Hammer, Frenchies and Block & Brush.

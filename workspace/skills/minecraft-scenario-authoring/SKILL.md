---
name: minecraft-scenario-authoring
description: Create or repair repeatable Minecraft GameTest, copied-world, or multiplayer client fixtures and assertions for a specified gameplay regression.
---

When player behavior changes, update the owning mod's version-specific Field Day recipe, station instructions and readback checks. Use `C:/code/minecraft/workspace/tools/playtest/field_day.py` to build missing targets. Commit recipes and checks only. Use a fresh copy per scripted run and keep isolated GameTests for controlled setups. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

For a reconstruction dataset, encode the requested structures, placement dimensions, block states, camera and lighting in a repeatable disposable fixture. Preserve the assigned layout-family split, hand off server readback and native capture metadata for first-hit visible labels, and provide one runnable pilot. See `training/TARGETED_CAPTURES.md` in the reconstruction checkout.

Start with the action a player takes and the observable result that distinguishes success from the regression. Find the closest named case and its normal runner in the assigned checkout. Use a headless GameTest when server state establishes the outcome. If the assertion depends on client controls, rendering or reconnects, prefer a windowless runner where supported. Use in-game scripting for actions and framebuffer capture for screenshots. Require Windows input only when it is part of the behavior under test. Use distinct player identities when the assertion depends on who acts or receives feedback.

Before encoding a new control or progression rule in a test, check whether the intended gesture or prerequisite has been decided. If the brief and existing behavior leave a meaningful choice open, send the coordinator the two player outcomes. Reuse the answer in the assertion.

For an interrupted action, choose a pattern from [minecraft-state-lifecycle](../minecraft-state-lifecycle/SKILL.md). Derive the expected layout or ownership ledger independently of the implementation. Show the reviewer the assertion that fails on the broken sequence. Include a valid control and identify any setup that could clear pending state before the assertion.

Own the scenario, its fixture and its registration with the runner. Reuse the suite's disposable-world setup. Keep spawn points, handoff positions and observers inside the intended loaded chunks unless unloading is the condition under test. Set up that condition explicitly when it matters. For restart coverage, drive the transition before saving and assert on the reopened world.

Synchronize on observable state with a bounded deadline. For transient visuals or audio, observe the frame or channel while the effect is active. Assert the outcome through the tested entry point. For example, a courier scenario can check the recipient's actual inventory and the sender's remaining stack after acceptance.

For FloraFauna progression, start the player before the relevant unlock. Check what they see or hear, read the actual hint, then take the Survival action it suggests using what the player has earned. Assert the result and identify any steps supplied by fixture setup. If the hint leaves the next action unexplained, record where guidance stops.

For Resonant Bloom onboarding, reuse `scripts/test_dev_world.ps1 -Scenario onboarding -Target 26.3` (or `26.1.2`, with `-SourceWorld` for a closed save). The fixture places a bloom. Breaking it triggers first-contact chat and spores. The player collects two pollen, receives the hint to eat one, and consumes one to become ready to bind. For natural frequency, use `python scripts/sample_bloom_density.py` through the Headless checkout launcher. Report bloom and chunk counts by biome for its fixed 26.3 seed. Those counts measure generated density. The client case measures guidance after contact.

For a visual regression, pick the observer and camera that can see the defect. A seated passenger's first-person view answers what that passenger sees. A dockside profile can expose clipping through the boat rail. Give each selected capture a filename identifying the viewpoint and state. For controls, drive the relevant input sequence and assert the resulting selection or game state after release.

For silhouette or motion changes, use the same viewpoint, scale and lighting for before/after captures. For a kick, glance or other moving part, sample distinct poses while the action is active. Inspect the failed frame before adjusting a pixel threshold. If light or weather affects the measurement, set it in the disposable world and wait for the client to observe it.

For a timed remote-destination GameTest, prepare the landing floor, headroom and surrounding chunks needed for entity ticking before starting the timed trip. When unloading is part of the behavior, allow the chunks to unload and assert that transition. This keeps terrain generation time from masking a courier or recall failure.

Return the changed paths, case selector, target, setup, invocation and expected failure signal to the verification owner. Identify which capture or assertion answers each visual or input question. Include any author-side checks already run so the playtester can reuse the evidence.

Commit completed fixture changes. Follow the GitHub publishing in `C:/code/minecraft/AGENTS.md` and verify the integrated remote commit if you own publishing. A separate feature push is optional.

For a cross-mod change use [minecraft-ecosystem](../minecraft-ecosystem/SKILL.md) to check consumers and scenario coverage. The full FloraFauna development set includes Hammer, Frenchies and Block & Brush.

Follow the [version parity scope](../minecraft-version-parity/SKILL.md) for standalone mods. Keep experiments on 1.21.1 NeoForge. Send scope questions to the coordinator. For a full pass, trace the shared implementation and regression case across every declared target. Check loader registration, target overlays and generated resources for omissions.

Give each scenario an unambiguous terminal marker tied to its assertion. Document a negative control that fails when the behavior is absent. See [merge and gameplay evidence](../../docs/verified-delivery.md).

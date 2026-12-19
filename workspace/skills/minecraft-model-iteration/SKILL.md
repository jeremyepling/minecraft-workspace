---
name: minecraft-model-iteration
description: Create and refine Minecraft tool models and textures, including Hammer and Builder’s Workshop. Compare inventory, both hands and dropped tools to vanilla. Check Frenchie outfit and carrier fit and apply saved Blockbench edits.
---

For the standalone mods, follow the [version parity scope](../minecraft-version-parity/SKILL.md). Keep previews on the feature branch for 26.3 Fabric. Before merging, verify all supported targets. Route unclear scope to the coordinator.

For save-based Field Day captures use fresh matching copies and keep station, lighting and camera consistent across revisions. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Translate the requested change into something visible in a particular pose. Use body landmarks and the requested direction. "Cover more of the dog's side" changes the panel's height or length. "Sit closer to the chest" changes its offset. For a Hammer tier recolor, keep the existing silhouette and inspect the color on the held item. Proceed when the intended edit is clear.

If "bigger" still leaves two different fits plausible after looking at the current model, ask "Should the satchel cover more of the dog's side, or stick out farther from its body?" A request to move it toward the head already specifies the direction. When the result depends on how the model looks in motion, make one representative preview first. If choosing its treatment still affects several variants, show that preview and ask which visible detail to carry through.

Start with the player's latest authored asset. Check the assigned checkout's diff, including new art and linked PNGs. If the player edited another worktree or a OneDrive copy, compare that named file and its textures before applying the edit. Preserve independent hand edits on either side. If they conflict on the same part and the intended version is unclear, show that specific difference.

- **Frenchies.** Look for `art/blockbench/adventure-outfits/Start Here.md` in the checkout that owns the outfit. Follow its map from the editable group to the Java outfit or carrier model and runtime PNG. Keep linked textures beside the editable project. A saved Blockbench edit still needs to reach the runtime asset used in the requested pose.
- **Hammer.** Start at `src/main/resources/assets/florafauna/items/hammer.json` and follow the referenced models and textures for the requested stage and view. Keep a texture-only request confined to its appearance. Check whether the texture is shared by other stages before editing it.

Use one representative outfit or tier to check a new treatment early, then carry it through the requested set. Reuse saved captures or render offscreen if that can establish the fit. For a correction, reuse a matching before capture or take one before editing. When the model must be checked in-game, give the playtester the affected pose, observer and visible criterion. Use a scripted capture where possible and reserve the Windows mouse for steps that require it. For example, use the same side view in Elytra flight to compare pouch depth and see whether the paws clear its hem. Match camera, scale and lighting between captures. Report which editable and runtime assets changed and link the view that answers the request.

## Vanilla-style tool geometry

Inspect the target version’s own item definition, model parent and sprite for a comparable tool. An iron pickaxe shows handle angle and an iron axe shows how a wide head fits. For a vanilla-style tool, use the same `minecraft:item/handheld` parent and one transparent `layer0` sprite. Minecraft supplies flat faces, a thin edge, hand transforms and the dropped pose. Keep wood grain, metal bands, highlights and bevels in the pixels. Vanilla outlines often use darker shades of each material. Preserve approved art and deliberate custom models.

Compare at the same resolution, FOV, GUI scale, camera, light and dominant arm. Let the equip animation settle before capturing. For a new silhouette or pose, check these views.

- Check the inventory and hotbar at native scale. Compare silhouette, padding, diagonal handle, contrast and tier markers. Transparent margins change the apparent grip even with identical transforms.
- Equip the tool and reference in turn in the main hand, then swap each to the offhand with the other hand empty. Compare the grip angle, apparent thickness, head size and distance from the crosshair. Note exactly which edges crop the head and handle in each hand. Vanilla itself can crop a head. For parity, preserve its transforms and compare like for like before adding any custom offset. Check third person when the hand transforms change.
- Drop one item at a time on flat ground with a contrasting texture using normal player input in a disposable world. Check the item identity, landing and visible clearance, then compare scale, thickness, bob and rotation through several phases. Spin starts at different angles. A single edge-on frame cannot establish a missing face.
- Builder’s Workshop’s standalone `scripts/test_brush.ps1` exercises these views through the guarded scripted client. See its `docs/testing.md` and `ReachPlaytest` for the fixture. Pair resource checks for parent, texture and custom elements with actual game captures. Keep comparisons outside the worktree via `Save-PlaytestEvidence.ps1`.

For completed model or texture edits, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md` and verify the feature-branch push if you own publishing.

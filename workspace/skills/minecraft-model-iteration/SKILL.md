---
name: minecraft-model-iteration
description: Edit Frenchie outfits, carriers, and Hammer item models or textures from player feedback or saved Blockbench edits, and verify the resulting fit and appearance in Minecraft.
---

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Translate the requested change into something visible in a particular pose. Use body landmarks and the requested direction. "Cover more of the dog's side" changes the panel's height or length. "Sit closer to the chest" changes its offset. For a Hammer tier recolor, keep the existing silhouette and inspect the color on the held item. Proceed when the intended edit is clear.

If "bigger" still leaves two different fits plausible after looking at the current model, ask "Should the satchel cover more of the dog's side, or stick out farther from its body?" A request to move it toward the head already specifies the direction. When the result depends on how the model looks in motion, make one representative preview first. If choosing its treatment still affects several variants, show that preview and ask which visible detail to carry through.

Start with the player's latest authored asset. Check the assigned checkout's diff, including new art and linked PNGs. If the player edited another worktree or a OneDrive copy, compare that named file and its textures before applying the edit. Preserve independent hand edits on either side. If they conflict on the same part and the intended version is unclear, show that specific difference.

- **Frenchies.** Look for `art/blockbench/adventure-outfits/Start Here.md` in the checkout that owns the outfit. Follow its map from the editable group to the Java outfit or carrier model and runtime PNG. Keep linked textures beside the editable project. A saved Blockbench edit still needs to reach the runtime asset used in the requested pose.
- **Hammer.** Start at `src/main/resources/assets/florafauna/items/hammer.json` and follow the referenced models and textures for the requested stage and view. Keep a texture-only request confined to its appearance. Check whether the texture is shared by other stages before editing it.

Use one representative outfit or tier to check a new treatment early, then carry it through the requested set. Reuse saved captures or render offscreen if that can establish the fit. For a correction, reuse a matching before capture or take one before editing. When the model must be checked in-game, give the playtester the affected pose, observer and visible criterion. Use a scripted capture where possible and reserve the Windows mouse for steps that require it. For example, use the same side view in Elytra flight to compare pouch depth and see whether the paws clear its hem. Match camera, scale and lighting between captures. Report which editable and runtime assets changed and link the view that answers the request.

For completed model or texture edits, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md` and verify the feature-branch push if you own publishing.

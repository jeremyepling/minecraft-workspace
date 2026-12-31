---
name: minecraft-content-registration
description: Add or diagnose FloraFauna block, item or entity registration and trace its generated and authored resources through the affected Minecraft targets.
---

When a registry change affects a [Field Day station](C:/code/minecraft/workspace/docs/test-worlds.md), update the version-specific recipe and verify the placed block, item or entity on a fresh matching copy.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Start from the requested registry ID and a working neighbor in the same feature checkout. Read the relevant guides under its docs/development directory. If that branch lacks the guides, consult C:/code/minecraft/florafauna/main/docs/development for orientation and resolve source paths against the assigned branch.

- For blocks and their items, use add-block.md and block-wizard.md. Trace placement and inventory appearance separately through blockstate, model, item definition and texture. Include only the loot, recipe and tags the feature needs.
- For entities, use add-entity.md and entity-wizard.md. Follow the type and attributes through spawning and client renderer registration. Check how the renderer selects the texture for the requested variant. Use blockbench-integration.md when changing exported geometry or animations.
- For generated assets or data, use datagen-runner.md to locate the shared or target-specific provider. Run datagen in the feature checkout for the affected target, inspect the actual output for the ID, then run its consumer. For display names or messages, use translation-validator.md and verify the translation key used by the caller.

Report the affected IDs and targets. Distinguish resources verified in generated output from appearances and interactions observed in-game. Give the playtester a specific spawn, inventory or placement case when client verification matters.

For completed registration edits, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md` and verify the integrated remote commit if you own publishing. A separate feature push is optional.

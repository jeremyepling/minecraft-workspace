---
name: minecraft-item-custody
description: Trace ownership, counts and stack components across Minecraft transfers, recovery, crafting or undo when implementing, reviewing or playtesting those behaviors.
---

For Field Day transfer tests use a fresh matching copy per case. Disable any restocking between the initial inventory count and recovery assertions. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

For changes to shared stack insertion or accepted-count transfers, use the minecraft-toolkit skill to find affected consumers. Test the pure operation and verify the live inventory adapter at a failure boundary.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Pick a representative stack with a recognizable component such as a custom name, where the operation permits it. Identify every holder that can retain it during the action: for example an inventory slot, courier, saved pending transfer, machine buffer or dropped entity. Write down the expected counts at each holder before and after the action. For crafting, consumption and Creative actions, derive the expected changes from the applicable recipe or game-mode rule.

Trace the server-side point where the source relinquishes ownership and where the receiver accepts it. Follow remainders through partial insertion or batch crafting. Choose the failure boundary the change can actually hit, such as a full destination, vetoed action, repeated acceptance or reload with a transfer in flight. Inspect counts and components on both sides. Include serialized state when reopening it could recreate or lose the stack.

For exchanges, check what each source can provide before and after payment, including slots freed by the debit. Compare a full refund destination with one that gains sufficient space. Count overlapping provider links once. Inject a failure after a partial write where supported, then verify rollback and retry on the restored holders. For upgrades, exercise the actual recipe and compare the intended custom components on its output.

For review, identify the concrete sequence and the first incorrect holder or count. For testing, assert both sides of the transfer and explain which loss, duplication or component change the assertion would detect. Use the repo's existing reviewer or verification workflow for the surrounding task.

For completed code or fixture changes, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`. Hand read-only findings to the publishing owner.

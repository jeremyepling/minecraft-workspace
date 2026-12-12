---
name: minecraft-upstream-contribution
description: Implement or review focused contributions to another maintainer's Minecraft mod, including Building Wands, Powah and fixes in companion mods.
---

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Establish the owning repository, intended upstream branch and remotes. For an integration bug, trace the first incorrect behavior across the two mods before choosing where the fix belongs. Inspect the merge-base diff and the working tree separately so pre-existing edits stay attributable. Use the requested base or PR target. The local stable checkout can target a different Minecraft release.

Read the contribution guide, CI workflow and build configuration in the assigned branch. Find the closest neighboring implementation and its tests. Follow its naming, source layout, loader boundaries and formatting. Keep each edited file tied to the requested behavior or its regression check. Leave unrelated cleanup as a review note. When a local harness is needed to prove the change and the project does not ship that infrastructure, run it outside the proposed patch. Include regression tests that fit the project's established suite.

- For Building Wands, publish individual verified changes to Jeremy’s fork from their own upstream-based branches. Follow the workspace-config README for integration into `origin/playtest` and installed profile delivery. Preserve upstream PR branches and use the intended upstream base when reviewing or submitting. The integrated playtest build can include unrelated pending work.
- Building Wands: start with CONTRIBUTING.md and BUILD.md when present. Check how this branch shares source between versions and loaders. Edit the owning source, and follow a neighboring compatibility implementation when an API differs. For a placement-accounting change, cover partial success and the material actually consumed.
- Powah: check the branch's Gradle build and CI. Where configured, use spotlessCheck and its Eclipse formatter. Keep formatting edits scoped to the patch. For an energizing recipe change, verify energy, input and output for a partial or interrupted batch.

Run the narrowest existing check that demonstrates the changed behavior. Select additional targets when shared code affects them. Follow the Minecraft workspace guide for worktree and client scheduling. For interactions with another mod, use `minecraft-mod-compatibility` to compare the real builds and the same player or machine action.

For final review, name the upstream repository and base, and inspect the proposed diff against that base, including tests and new files. Explain any file whose purpose is unclear and flag unrelated hunks. Preserve the user's edits. For a reproduced regression, show stock and patched outcomes in the same player-facing units, with the expected value and tested builds. State which cases were demonstrated and any material limits. For review-only requests, return findings without editing.

For completed implementation, commit the scoped change and push the feature branch to the verified Jeremy-owned fork under GitHub publishing in `C:/code/minecraft/AGENTS.md`. Jeremy must approve pushes to someone else's repository or pull requests against it.

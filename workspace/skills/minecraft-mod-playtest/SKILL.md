---
name: minecraft-mod-playtest
description: Verify gameplay for FloraFauna, Hammer, Frenchies, Wands, Powah, and their integrations with headless checks by default. Use a game window or desktop input only when required.
---

Identify the exact checkout, Minecraft version and observable result. Read the checkout's development guide when present and inspect the selected runner's parameters. Record the commit and whether local edits are present. Use a focused JUnit method for pure rules and a filtered dedicated-server GameTest for gameplay.

Keep the game window closed by default. Use PowerShell 7 and the shared workspace launchers. `Invoke-MinecraftCheck.ps1` runs the script block inside the first checkout. Use `-Kind Build` for JUnit or package checks and `-Kind Headless` for dedicated-server GameTests. Include every checkout the run can write. Give independent scenarios disposable saves, game directories and distinct ports where applicable.

Only update the installed **26.1.2 Fabric** and **26.1.2 NeoForge** profiles. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build.

For Wands installed-profile delivery use `workspace/Build-PlaytestMod.ps1 wands` from the Minecraft root. It selects the integrated `playtest` branch. Run feature verification in the assigned checkout and report its revision separately.

Jeremy's default manual test profiles run 26.1.2 Fabric and NeoForge. Follow the [playtest profile skill](../minecraft-playtest-profile/SKILL.md) when assigned the manual-testing handoff. Verify and report the profile destinations after packaging the intended revision. Use `-PskipPlaytestSync` for package builds scoped to disposable checks.

For controls, rendering, HUD or client save/rejoin, start with checks that can establish the result without a window. Prefer a headless or offscreen client runner if the required behavior supports it. Check the runner's window, focus and mouse behavior before launching. Open a game window only when the required result depends on it or Jeremy requests a visible session. Prefer in-game scripted actions and framebuffer capture through `-Kind ScriptedClient`. Use `-Kind Client` for steps that require the Windows mouse, keyboard, foreground focus or desktop capture. If a required client assertion cannot run under a no-window constraint, report that assertion as unverified.

For a reconstruction training capture, verify the requested shapes and block states against server readback, capture native RGB and the actual pose and lighting, and spot-check first-hit labels and hashes. Use the requested frame IDs and immutable family split from the scenario author. See `training/TARGETED_CAPTURES.md` in the reconstruction checkout.

Examples from C:\code\minecraft\workspace (substitute the intended feature checkout):

~~~powershell
.\Invoke-MinecraftCheck.ps1 -Kind Build -Checkout ..\hammer\main -Run {
    .\gradlew.bat :26.1.2-neoforge:test --tests '*HammerConfigTest'
}
.\Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout ..\hammer\main -Run {
    .\gradlew.bat '-PgameTestFilter=hammer:hammer_tunnel_gaps' :26.1.2-neoforge:runGameTestServer
}
~~~

- Hammer: select the affected registered GameTest. For mining shapes, compare the changed coordinates with the expected footprint, including solid blocks beyond the gap and a marker outside the footprint. For placement, check the bridge and its untouched neighbors.
- Frenchies: select the affected registered GameTest for the target loader and version.
- FloraFauna: use the version-qualified Gradle task for the target. For interactions between mods, use `Invoke-ModSet.ps1` with `-Target`, `-Task runGameTestServer`, a registered `-GameTestFilter`, and explicit feature checkout overrides where needed. This launcher acquires its own checkout locks.
- Wands, Powah and their companion mods: use the runner and loader for the reported branch. For a third-party integration, use `minecraft-mod-compatibility` to select a real provider, run the control case, and report stock and patched observations when applicable.

If a fixture calls a handler directly, identify which part of the player's input path it bypassed. Before linking a capture or report from a temporary checkout, save it outside the worktree with `Save-PlaytestEvidence.ps1` and preserve any referenced files.

Inspect the report for the selected test ID or JUnit case, count, outcome, and scenario completion markers. A zero-test run, missing assertion, or client that only reached the title screen leaves the behavior unverified. Report expected versus observed, the command, revisions and relevant log, report or screenshot paths. Preserve the source save and use the runner's disposable copy. Re-run the affected case after a fix. Reserve a full pass for release, substantial integration, or an explicit request.

Hand the tested revision and evidence to the publishing owner. For completed repository edits in your assignment, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`.

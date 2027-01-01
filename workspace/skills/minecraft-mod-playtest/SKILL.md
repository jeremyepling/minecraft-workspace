---
name: minecraft-mod-playtest
description: Verify gameplay for FloraFauna, Hammer, Frenchies, Wands, Powah, and their integrations with headless checks by default. Use a game window or desktop input only when required.
---

Use the installed Invoke-MinecraftCheck.ps1 for each workload, even an isolated run. For modpacks follow [Workbench memory planning](C:/code/minecraft/workspace/docs/workbench.md#modpack-memory). Use -Modpack with the original client ZIP and -PackMode client, server or pair. Reserve the whole pair before either JVM. Wait for capacity, verify actual heaps and shut down cleanly.

For [two-player restart checks](C:/code/minecraft/workspace/docs/two-player.md), use the pinned 26.3 Fabric queue job and `-TwoPlayers` for Hammer, Block & Brush or FloraFauna. Frenchies uses its own 1.21.1 NeoForge endurance case. For [regression comparisons](C:/code/minecraft/workspace/docs/workbench.md#regression-baselines), record the exact setup and revision when archiving a scripted PNG. Compare matched station benchmarks on a quiet machine. Preserve a flagged measurement and its reference.

For manual and save-based scripted checks of Frenchies, Hammer, Block & Brush and FloraFauna, prefer a fresh copy of the closed Field Day baseline. Verify the exact Minecraft version, loader and loaded providers. Build missing targets from the shared recipe using `C:/code/minecraft/workspace/tools/playtest/field_day.py`. Keep isolated GameTests for cases that need them. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

For a toolkit change, use the minecraft-toolkit skill to verify the actual pin and packaged classes. Record whether the tested run used a local override. A shared wheel test should exercise both tools on the same binding.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Identify the exact checkout, Minecraft version and observable result. Read the checkout's development guide when present and inspect the selected runner's parameters. Record the commit and whether local edits are present. Use a focused JUnit method for pure rules and a filtered dedicated-server GameTest for gameplay.

Keep the game window closed by default. Use PowerShell 7 and the shared workspace launchers. `Invoke-MinecraftCheck.ps1` runs the script block inside the first checkout. Use `-Kind Build` for JUnit or package checks and `-Kind Headless` for dedicated-server GameTests. Include every checkout the run can write. Give independent scenarios disposable saves, game directories and distinct ports where applicable.

Use 1.21.1 NeoForge for standalone main and feature builds. Request all installed profiles explicitly with `-AllProfiles`. Integration Preview uses verified main builds, published Brine and Building Wands from playtest. Use Feature Playtest for isolated reviews and Practice Worlds for main exercises. Never install feature jars into shared profiles. Only verified pack updates go to Riverside. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies, Block & Brush and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build.

For Wands installed-profile delivery use `workspace/Build-PlaytestMod.ps1 wands` from the Minecraft root. It selects the integrated `playtest` branch. Run feature verification in the assigned checkout and report its revision separately.

Follow the [assigned scope](../minecraft-version-parity/SKILL.md) and send questions to the coordinator. Use **1.21.1 NeoForge** for fast integration. Run a focused test or use `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Iterate` for a single-target build. Every standalone mod feature, control, UI change and fix must ship on every supported Minecraft version and both loaders. Keep behavior and regression cases shared. Isolate API, data format and optional provider differences in adapters. Before merging a feature, run `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Full` from the workspace for each affected mod. Verify the changed gameplay path on applicable targets and report missing fixtures separately. A successful build alone does not verify gameplay. Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request. Follow the [playtest profile skill](../minecraft-playtest-profile/SKILL.md) when assigned the manual-testing handoff. Verify and report the profile destinations after packaging the intended revision. Use `-PskipPlaytestSync` for package builds scoped to disposable checks.

For controls, rendering, HUD or client save/rejoin, check for the guard startup message in each client log. A scripted click, GUI screenshot, model pose, or simulated key press does not require physical mouse capture. Do not launch a client that bypasses the guard on the shared desktop. For a genuine mouse-lock test, explain why it needs capture, use the desktop lock only for that step, and close the disposable client afterward.

When assigned an eligible standalone gameplay review, finish with the [Workbench handoff](../../docs/dashboard.md#hand-off-a-gameplay-review). Return the revision and verified Playtest link, or the concrete blocker and next step if the button is absent or stale.

Use ScriptedClient for background and offscreen tests. Verify `Minecraft playtest: all sound muted` in the log. The launcher mutes every sound category and routes OpenAL Soft to a silent device. Visible tests mute music and silence all audio on focus loss or minimization. Look for `Minecraft playtest: background audio guard active` on visible runs. For unsupported mappings set `soundCategory_master:0.0` in the disposable game directory before launch. Leave personal profiles and system audio unchanged.

For a reconstruction training capture, verify the requested shapes and block states against server readback, capture native RGB and the actual pose and lighting, and spot-check first-hit labels and hashes. Use the requested frame IDs and immutable family split from the scenario author. See `training/TARGETED_CAPTURES.md` in the reconstruction checkout.

For [Frenchies restart verification](C:/code/minecraft/workspace/docs/workbench.md#save-and-multiplayer-checks), run Invoke-WorkbenchEndurance.ps1 from the installed workspace. It acquires the headless lock itself. Verify the two results and runtime pins. Use [matched comparisons](C:/code/minecraft/workspace/docs/workbench.md#visual-and-performance-comparisons) for existing captures or equivalent timing runs. Return receipt IDs and any gaps to the coordinator.

For [standalone save checks](C:/code/minecraft/workspace/docs/workbench.md#save-and-multiplayer-checks), use `./Invoke-WorkbenchPersistence.ps1 -SourceId <passing-queue-id>` with the clean 26.3 Fabric artifact. It takes the isolated headless lock. Check the exact revision, both server logs, and the Hammer settings, Block & Brush brush preset or FloraFauna anchor link. Keep player actions, upgrades and multiplayer claims separate from these console checks.

For [two-player GameTests](C:/code/minecraft/workspace/docs/workbench.md#two-player-gametests), run `./Invoke-WorkbenchMultiplayer.ps1 -Mod <project>` from the installed workspace. It takes the headless lock. Use it for Hammer tool independence, Block & Brush conflicting undo or FloraFauna stale chamber menus on clean main. Report the exact selector, target and receipt. These checks keep the server running.

### Private Windows client startup

If an isolated 26.3 Fabric client repeatedly exits with `0xC0000005` during resource loading without a HotSpot report, preserve the original log. A Win64 Python fixture using a private desktop can opt into `workspace/tools/playtest/client_trace.py`. This changes startup timing and reports unhandled native exceptions. Keep the hidden ScriptedClient guard and the same jar, save isolation and assertions. Do not apply tracing to a player's game, Gradle daemon or ordinary headless checks.

In the fixture, import `client_trace` from the installed workspace tools/playtest directory. OR `client_trace.creation_flags()` into the private Java child's CreateProcessW flags. On the same thread call `client_trace.trace_child(pi.pid, timeout_seconds)` before waiting for the process. On timeout terminate only that disposable child and fail the check. Require exit zero, the guard, the scenario completion marker and expected captures. Report traced passes separately from untraced failures. A traced pass alone cannot identify the faulty component.

Examples from C:\code\minecraft\workspace (substitute the intended feature checkout):

~~~powershell
.\Invoke-MinecraftCheck.ps1 -Kind Build -Checkout ..\hammer\main -Run {
    .\gradlew.bat :1.21.1-neoforge:test --tests '*HammerConfigTest'
}
.\Invoke-MinecraftCheck.ps1 -Kind Headless -Checkout ..\hammer\main -Run {
    .\gradlew.bat '-PgameTestFilter=hammer:hammer_tunnel_gaps' :1.21.1-neoforge:runGameTestServer
}
~~~

- Hammer: select the affected registered GameTest. For mining shapes, compare the changed coordinates with the expected footprint, including solid blocks beyond the gap and a marker outside the footprint. For placement, check the bridge and its untouched neighbors.
- Frenchies: select the affected registered GameTest for the target loader and version.
- FloraFauna: use the version-qualified Gradle task for the target. For interactions between mods, use `Invoke-ModSet.ps1` with `-Target`, `-Task runGameTestServer`, a registered `-GameTestFilter`, and explicit feature checkout overrides where needed. This launcher acquires its own checkout locks. For direct four-mod scripted clients use `Invoke-ModSet.ps1 -Task testIntegrations -Scenario companions` with the same target, loader and checkout overrides. It isolates clean sources and preserves uncommitted edits under their original checkout locks.
- Wands, Powah and their companion mods: use the runner and loader for the reported branch. For a third-party integration, use `minecraft-mod-compatibility` to select a real provider, run the control case, and report stock and patched observations when applicable.

For [retained state](../minecraft-state-lifecycle/SKILL.md), report whether the check posted a synthetic event, moved a player between levels, drove the real client control or reopened stored state. Identify which object or save was reloaded. Check the selected case's completion marker. Report uncommitted changes alongside the base revision and reserve revision-specific evidence for a matching clean tree.

If a fixture calls a handler directly, identify which part of the player's input path it bypassed. Before linking a capture or report from a temporary checkout, save it outside the worktree with `Save-PlaytestEvidence.ps1` and preserve any referenced files.

Inspect the report for the selected test ID or JUnit case, count, outcome, and scenario completion markers. A zero-test run, missing assertion, or client that only reached the title screen leaves the behavior unverified. Report expected versus observed, the command, revisions and relevant log, report or screenshot paths. Preserve the source save and use the runner's disposable copy. Re-run the affected case after a fix. Reserve a full pass for release, substantial integration, or an explicit request.

Hand the tested revision and evidence to the publishing owner. For completed repository edits in your assignment, follow the GitHub publishing in `C:/code/minecraft/AGENTS.md`.

For a cross-mod change use [minecraft-ecosystem](../minecraft-ecosystem/SKILL.md) to check consumers and scenario coverage. The full FloraFauna development set includes Hammer, Frenchies and Block & Brush.

For standalone changes use Workbench `integration-change` to select affected shared checks. Run the full four-mod matrix for explicit requests and release preparation. Keep focused gameplay and standalone parity coverage. Workbench isolates combined clients in temporary detached worktrees. Preserve the checkout guards and keep dependent save and reload phases ordered.

## brine client

Use the registered brine checkout or its assigned worktree and workspace/docs/brine.md. Invoke-MinecraftParity.ps1 runs shared Node tests and pack-client builds on the selected targets. Use a matching private host and disposable singleplayer client for gameplay. Keep the 26.3 Fabric lab separate. Field Day, integrated mod suites and toolkit pins apply to the gameplay mods.

Before a shipped feature test, preview gameplay targets. Use gameplay begin before each case and gameplay finish with its named success marker and fresh evidence, or report the failure. Keep each protected launch and expected assertion independent. See [merge and gameplay evidence](../../docs/verified-delivery.md).

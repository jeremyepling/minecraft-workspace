---
name: minecraft-wands-deep-playtest
description: Run a deep Building Wands gameplay and compatibility matrix across the Minecraft versions and loaders in a selected revision. Suggest this skill when comprehensive Wands coverage would help. Run it only when Jeremy explicitly requests the deep playtest.
---

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

# Deep Building Wands playtest

Run this workflow only after Jeremy explicitly asks to run the deep playtest. A request for a code review, bug fix, targeted regression, skill recommendation, or test plan does not start the matrix. When suggesting it, describe the coverage it would add.

Resolve the Wands revision and intended release scope using the shared Minecraft `AGENTS.md`, the owning checkout's `BUILD.md` and `CONTRIBUTING.md`, `versions/*/gradle.properties`, and its README. Include each maintained Stonecutter target and Quilt runtimes for compatible Fabric artifacts. Treat a preview port as its own revision and runtime. Record the candidate SHA, build target, JAR hash, Java and loader versions, and exact provider builds. For an existing regression use the same case and inputs on stock and candidate builds.

Use the shared Minecraft playtest, compatibility, scenario-authoring and item-custody workflows. See [the scenario catalog](references/scenarios.md) for coverage and existing evidence. Sequence the run as follows.

1. Verify the production JAR and start a dedicated server on each target before running gameplay. Build once per revision and target. Use separate disposable saves, logs, game directories and ports. Use `workspace/Invoke-MinecraftCheck.ps1` with all writable checkouts and keep independent jobs isolated.
2. Run every supported mode/action pair plus Copy on each eligible runtime. Assert exact position and state changes, untouched controls, and inventory, drop, XP and durability deltas. Reuse the same fixtures through loader-specific entrypoints.
3. Drive each mode and available action selection through Wands' client controls on each eligible runtime. Compare preview with server mutations. Use a scripted client and framebuffer captures for rendering checks. Use real loaded compatibility mods and distinct players where applicable.
4. Keep the source fixtures intact. Record each expected and observed result with the candidate or stock revision, target, provider, command, case ID and evidence path. Distinguish assertion failure, startup failure, unavailable compatible artifact and unrun case. Require the expected assertions and completion marker for a pass. Save selected evidence with `workspace/Save-PlaytestEvidence.ps1` before linking it from a disposable checkout.

Start from the existing suite and runtime probes. Where a case or loader adapter is missing, add a focused fixture in a test checkout or report the remaining gap. A build, title screen, direct server handler and real client gesture establish different coverage. Report which entrypoint each run reached.

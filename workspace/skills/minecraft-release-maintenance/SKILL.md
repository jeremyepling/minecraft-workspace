---
name: minecraft-release-maintenance
description: Maintain FloraFauna, Hammer, Builder's Workshop and Frenchies across Minecraft Java feature releases, patches and snapshots. Use for scheduled main integration, release checks, version coverage audits, and Fabric or NeoForge ports.
---

For the standalone mods, follow the [version parity scope](../minecraft-version-parity/SKILL.md). Keep previews on the feature branch for 26.3 Fabric. Before merging, verify all supported targets. Route unclear scope to the coordinator.

For the four standalone mods, follow [Main patch and local builds](../../docs/release-management.md) before packaging.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Run from Jeremy's controller chat in C:\code\minecraft. Run main integration Thursdays at 9 a.m. Eastern. Run release maintenance Thursdays and Saturdays at 8 p.m. Eastern.

### Thursday morning main integration

- Read the workspace and repository guides, then fetch origin for FloraFauna, Hammer, Builder's Workshop and Frenchies. Locate each maintained numbered branch and its registered worktree. Integrate the fetched destination tip and the latest committed main history. If local main and origin/main have diverged, reconcile both without discarding commits. Preserve uncommitted work by using an isolated checkout when necessary.
- Merge main into each version branch with new commits to integrate. Keep its Stonecutter targets, loader pins and version-specific adaptations. Resolve conflicts in the owning repository. For version-specific regressions use the version-parity skill and follow the workspace delegation rules. A clean branch that already contains the current main and has valid evidence can reuse those results.
- On changed branches, build, run unit tests and headless GameTests for the supported targets with available loaders. Verify the registered standalone mods together on matching targets. Use existing scripted client checks for changes that need them. Where an upstream loader is unavailable, document the precise blocker and finish testing available targets.
- Publish verified merges to the numbered branches. Record main and branch tips, tested targets, evidence and blockers in the controller chat for the evening port run. Keep failed branches available for diagnosis and report the blocker. Leave release discovery and dependency upgrades to the evening run.

### Evening release maintenance

Run `scripts/Get-ReleaseInventory.ps1` for the local branch inventory and official release candidates in one call. Its API and NeoForge entries are candidates. Check the artifact's declared game range and, for previews, the source port's actual game version before selecting a build.

1. Read the workspace guide. Fetch the numbered branch tips and use the Thursday morning handoff and the latest verified evidence as the starting point. Compare each branch's Stonecutter targets, jar metadata and runtime checks with the official candidates. Use the numbered branches for evening edits.
2. Query Mojang's version_manifest_v2.json on piston-meta.mojang.com for patches to maintained lines and the latest snapshot, pre-release, release candidate or stable release for each new line. Start future lines such as 27.1 on their first public snapshot. Skip the historical 26.2 gap. Use official Fabric Meta, Fabric API Maven metadata and NeoForge Maven metadata to identify compatible updates. When NeoForge has only a source port, compare its revision with the last failed or successful build before rebuilding. Distinguish an unavailable loader from a mod regression.
3. Use direct metadata queries and scripts for routine polling. If upstream and verified targets match, end the heartbeat quietly. Integrate new viable Minecraft and loader updates in the same run, verify them, and push the tested updates to their numbered branches.

### Fix, retest and publish in either run

- When a merge, build or test fails, diagnose the failure, fix the in-scope cause, and rerun the affected checks. Repeat until the changes are verified or a concrete blocker requires upstream work or user input. After the final fix, rerun the applicable integration checks against the revisions you will push.
- Continue independent branches and loaders through verification and push when another target is blocked. Verify the published tips. Report what shipped, what was tested and the exact remaining blocker. The Thursday morning report is the handoff for that evening's port run.

### Route model effort

Keep one controller. For a worker, explicitly choose the model and reasoning effort when spawning it and pass a self-contained brief. Use GPT-6 Luna low for established checks, log counts and inventory. Use GPT-6.2 Sol low or medium for ordinary Stonecutter edits, patch metadata and compatible loader bumps. Use GPT-6.3 Astra medium for a substantial new port and high when a difficult API or gameplay regression warrants it. Reuse existing results. Escalate only the unresolved part and record which model actually ran. A skill guides worker selection; the scheduler or chat determines the controller's own model.

### Implement and verify

- Keep one long-lived numbered branch per feature line per mod, with both loaders, all supported patch versions and the latest feasible preview on it. Use registered worktrees and the workspace feature helper. Keep preview changes on that branch through the feature release. Merge to main only after the official feature release, verification and the project's normal integration workflow.
- Apply the version-parity skill. Keep gameplay shared with Stonecutter version conditions or replacements for API differences, target-specific properties and resources where needed. Preserve older working targets. Where an existing jar supports multiple patches, install that jar on each exact runtime before claiming compatibility.
- Use the workspace check launcher. Inspect packaged mod IDs, game predicates and loader/API requirements. Build, run unit and headless GameTests on the changed game/loader combinations, and verify the registered standalone mods together. Use the playtest role for integration. Add a scripted client check for client controls, rendering or save/rejoin where affected.
- If one loader is blocked, finish the other and record the upstream version, revision and failure. Publish verified branch updates under Jeremy's publishing rules. For a material change, record branch tips, exact tested versions, test counts, usable jars or evidence and remaining blockers in the controller chat. Distinguish third-party declared compatibility from local runtime results in comparison tables.

For manual release checks rebuild stale baselines from the matching packaged jars. Keep generated saves out of release artifacts. Follow the [Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

---
name: minecraft-release-maintenance
description: Maintain FloraFauna, Hammer, Builder's Workshop and Frenchies across Minecraft Java feature releases, patches and snapshots. Use for scheduled main integration, release checks, version coverage audits, and Fabric or NeoForge ports.
---

For the standalone mods, follow the [version parity scope](../minecraft-version-parity/SKILL.md). Keep previews on the feature branch for 26.3 Fabric. Before merging, verify all supported targets. Route unclear scope to the coordinator.

For the four standalone mods, follow [Main patch and local builds](../../docs/release-management.md) before packaging.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

Use [change-driven Workbench checks](../../docs/workbench.md#change-driven-integration-checks) for the four standalone mods. Inspect [dependency candidates](C:/code/minecraft/workspace/docs/dependency-watch.md) and [regression results](C:/code/minecraft/workspace/docs/regression-watch.md) alongside patch inventory. Keep proposed dependency changes separate from approved patch transitions. For an actual release follow minecraft-release-readiness and minecraft-release-marketing.

### Inventory and patch retirement

Run `scripts/Get-ReleaseInventory.ps1 -PolicyOnly` before integration or release work. It compares Mojang's official manifest with each registered standalone main checkout. Review `buildTargets`, `unrecognized` and `patchActions`. Investigate unknown targets. A stable patch supersedes all lower patches in the same major.minor immediately. Keep 1.21.1 pinned as a legacy compatibility target and skip the historical 26.2 gap. Previews never supersede a stable release.

1. Use the registered main checkout for stable targets. Fetch origin and create an isolated feature worktree from current main for changes. Treat historical numbered branches as references. Integrate main only into active preview worktrees with pending work.
2. For an active superseded target, prepare and commit both loaders of the latest stable patch. Move any still-required shared sources and resources to the live version and adjust references first. Confirm loader compatibility. Report blocked ports and exclude superseded builds from release work.
3. Run `scripts/Get-ReleaseInventory.ps1 -ApplyCheckout <clean-feature-checkout>` in each affected repository. This retires tracked Stonecutter inputs and prunes CI and publishing entries. Check settings, version aliases, loader predicates, providers, scripts and docs. Update the shared Field Day recipe, parity guidance and test fixtures in workspace-config. Install and check the shared changes. Verify only the current matrix.
4. For inactive records with state `remove`, run the same apply command on a fresh feature worktree. The [calendar-month cutoff](../../docs/release-management.md#minecraft-patch-support) uses the first stable successor's releaseTime. Confirm the diff removes only expired inputs. Preserve saves, profiles, generated outputs, history and published artifacts. Verify and publish. Recheck inventory against main after either operation.

### Main integration when requested

Fetch the latest main and active preview tips. Preserve pending changes. Integrate new main commits into active previews, keeping loader pins and version-specific adaptations. Reuse verified evidence for unchanged inputs. Record tested targets, revisions, blockers and evidence for the evening run. Leave new port discovery and dependency upgrades for that run.

### Release maintenance when requested

Run `scripts/Get-ReleaseInventory.ps1` for official release and loader candidates. Check each artifact's declared game range and, for previews, the source port's actual game version before selecting a build. Use Fabric Meta, Fabric API and NeoForge Maven metadata. When NeoForge has only a source port, compare its revision with the last build before rebuilding. Distinguish unavailable loaders from mod regressions.

Start future lines on their first public snapshot. Keep the latest feasible preview isolated until stable release. For unchanged inputs with no due retirement, end the heartbeat quietly. Otherwise integrate viable updates using the steps above.

### Fix, retest and publish in either run

- When a merge, build or test fails, diagnose the failure, fix the in-scope cause, and rerun the affected checks. Repeat until the changes are verified or a concrete blocker requires upstream work or user input. After the final fix, rerun the applicable integration checks against the revisions you will push.
- Continue independent branches and loaders through verification and push when another target is blocked. Verify the published tips. Report what shipped, what was tested and the exact remaining blocker.

### Route model effort

Keep one controller. For a worker, explicitly choose the model and reasoning effort when spawning it and pass a self-contained brief. Use GPT-6 Luna low for established checks, log counts and inventory. Use GPT-6.2 Sol low or medium for ordinary Stonecutter edits, patch metadata and compatible loader bumps. Use GPT-6.3 Astra medium for a substantial new port and high when a difficult API or gameplay regression warrants it. Reuse existing results. Escalate only the unresolved part and record which model actually ran. A skill guides worker selection; the scheduler or chat determines the controller's own model.

### Implement and verify

- Use the workspace feature helper and registered worktrees. Merge stable updates after verification under the owning project's normal integration workflow.
- Apply the version-parity skill. Keep gameplay shared with Stonecutter conditions or replacements for API differences and target-specific properties and resources where needed.
- Use the workspace check launcher. Inspect packaged mod IDs, game predicates and loader/API requirements. Build, run unit and headless GameTests on the changed game/loader combinations, and verify the registered standalone mods together. Use the playtest role for integration. Add a scripted client check for client controls, rendering or save/rejoin where affected.
- If one loader is blocked, finish the other and record the upstream version, revision and failure. Publish verified branch updates under Jeremy's publishing rules. For a material change, record branch tips, exact tested versions, test counts, usable jars or evidence and remaining blockers in the controller chat. Distinguish third-party declared compatibility from local runtime results in comparison tables.

For manual release checks rebuild stale baselines from the matching packaged jars. Keep generated saves out of release artifacts. Follow the [Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

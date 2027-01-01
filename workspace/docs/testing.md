# Verification

Use [Workbench](workbench.md) to keep a local history of parity runs, ecosystem results and archived reports. Run `python -B tools/workbench.py refresh` from the installed workspace to refresh the dashboard.

Use the [queue](workbench.md#scheduling-checks) to overlap independent builds, check cached jars and prepare private standalone Field Day saves. Run the actual gameplay scenario separately.

Use [Field Day](test-worlds.md) to rebuild and copy version-specific manual and scripted playtest worlds from the shared recipe.

Use **1.21.1 NeoForge** for fast integration. Run a focused test or use `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Iterate` for a single-target build. Every standalone mod feature, control, UI change and fix must ship on every supported Minecraft version and both loaders. Keep behavior and regression cases shared. Isolate API, data format and optional provider differences in adapters. Before merging a feature, run `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Full` from the workspace for each affected mod. Use the [risk-based merge checks](verified-delivery.md) to select gameplay targets and report optional fixture gaps. A successful build alone does not verify gameplay. Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request.

### Choosing a check

- **Iterate** when Jeremy asks to try an idea, tune it or show a preview. Keep the feature worktree and use a focused scenario or the single-target build. Use the [Feature Playtest handoff](dashboard.md#hand-off-a-gameplay-review) for an isolated manual review. Leave main and its version untouched.
- **Full** when preparing a completed feature for main or when a wide pass is requested. Port the shared behavior and regression, adapt compatibility code, check every target and exercise the changed gameplay. For verification alone, report findings without publishing. For delivery, follow [release management](release-management.md).
- Keep the agreed scope on follow-ups. If unclear, the coordinator asks whether to keep iterating on 1.21.1 NeoForge or prepare the full cross-version release. Workers send uncertainty to the coordinator.

```powershell
$checkout = '../builders-workshop/worktrees/my-feature'
./Invoke-MinecraftParity.ps1 -Checkout $checkout -Scope Iterate
./Invoke-MinecraftParity.ps1 -Checkout $checkout -Scope Full -Plan
```

Omit `-Plan` to execute the selected scope. Both modes validate the target inventory. Only the selected Gradle tasks run. Neither mode launches gameplay, installs a profile or publishes changes.

### Verifying a feature across versions

From the installed workspace, use `./Invoke-MinecraftParity.ps1 -Checkout ../builders-workshop/worktrees/my-feature` with the actual mod checkout. The default scope is `Full`. Add `-Plan` to inspect the tasks without building. This checks both loader rows for each [supported game](../worlds/field-day.json), the declared Minecraft version and any CI or publishing manifests. Each target runs JUnit, assembles a disposable jar and compiles the shared scripted client. A target with no executed JUnit cases fails. Keep the exact server case IDs and client actions in the test report. See [the parity decision](decisions/006-version-parity.md).

Run these commands in the installed workspace with PowerShell 7, Python 3.11+ and JDK 25.

```powershell
./Get-MinecraftImpact.ps1 -Mod builders-workshop
./Test-MinecraftEcosystem.ps1 -Target 1.21.1 -Loader neoforge
./Invoke-ModSet.ps1 -Task assembleDevMods -Loader neoforge -SkipPlaytestSync
./Get-MinecraftHealth.ps1 -Loader neoforge -Profiles
```

Test-MinecraftEcosystem validates registry structure, checkout layout, mod IDs, targets, guides and pinned sources. Add -CheckJars after packaging every consumer target. -Profiles checks the matching installed profile (1.21.1 NeoForge, 26.1.2 on either loader or 26.3 Fabric) by declared identity and SHA-512 against build and receipt. -RequireEvidence rejects stale and untested checks. A health row describes only its named check.

## Interrupted actions

For [stateful features](../skills/minecraft-state-lifecycle/SKILL.md), start with one counterexample and one valid retry. Record the case ID, expected failure on the broken sequence, assertion, elapsed time and any path bypassed. Inspect test counts and named completion markers. Distinguish a simulated event from an actual transfer, a handler call from a client gesture, and decoding saved data from reopening a world. Mark checks run against uncommitted files as local iteration and identify the files.

Block & Brush's `./scripts/test_brush.ps1 -Loader Fabric -TravelOnly` runs the travel and reconnect checks without the art comparison. Repeat with NeoForge for loader-specific behavior. Use the protected ScriptedClient launcher. Select the exact game with `-Target`. The five-mod ecosystem case requires a matching Wands jar. Reserve wider suites for explicit requests. The multiplayer Block & Brush GameTest reopens its on-disk journal with two live players. The Frenchies delivery case reloads player data, while FloraFauna partial recovery restores its husk from serialized block data.

## Evidence

Wrap an existing self-checking command. A failing command must throw or exit nonzero. The wrapper refuses dirty participating checkouts and changed revisions during the check. Results are local under `.tmp/ecosystem/<target>/`. Each result names its project revisions, contract digest and time. A missing result is UNTESTED. A changed revision, dirty tree or changed contract is STALE. A new run supersedes the last result for the same scenario, Minecraft target and loader.

```powershell
./Invoke-EcosystemCheck.ps1 -Scenario build-hammer -Loader neoforge -Run {
    ./Invoke-MinecraftCheck.ps1 -Checkout ../hammer/main -Kind Build -Run {
        ./gradlew.bat :1.21.1-neoforge:test :1.21.1-neoforge:assemble -PskipPlaytestSync
    }
}
```

Use the same wrapper with the following scenario names and a ScriptedClient launcher. Lock every source-built checkout, use matching jars from the registered branches and verify the mouse guard. Verify actual loaded versions before interpreting a pass.

| Scenario | Runner |
| --- | --- |
| companions | FloraFauna scripts/test_dev_world.ps1 -Scenario companions -DevMods all -SourceWorld <closed-save> |
| shared-wheels | Hammer scripts/test_hammer.ps1 -Scenario shared-wheels -WorkshopJar <matching-jar> -SourceWorld <closed-save> |
| building-tools | Block & Brush scripts/test_brush.ps1 -Ecosystem -Loader Fabric or NeoForge |
| brush-studio | Block & Brush scripts/test_brush.ps1 with the selected loader |

Run headless GameTests for world changes. For transfer changes include the [item custody checks](../skills/minecraft-item-custody/SKILL.md). Only packaged, matching provider versions support a compatibility claim. Keep captures, saves and local settings outside Git.

# Verification

Use [Field Day](test-worlds.md) to rebuild and copy version-specific manual and scripted playtest worlds from the shared recipe.

Use **26.3 Fabric** as the single local target for the four standalone mods. Run the smallest relevant check, such as a filtered :26.3-fabric:test or one matching scenario. Leave the full matrix to background CI. Expand only for a requested target or wider pass. If a fixture is unavailable on this target, state the gap and use the closest focused 26.3 Fabric check. Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request.

Run these commands in the installed workspace with PowerShell 7, Python 3.11+ and JDK 25.

```powershell
./Get-MinecraftImpact.ps1 -Mod builders-workshop
./Test-MinecraftEcosystem.ps1 -Target 26.3 -Loader fabric
./Invoke-ModSet.ps1 -Task assembleDevMods -Loader fabric -SkipPlaytestSync
./Get-MinecraftHealth.ps1 -Loader fabric -Profiles
```

Test-MinecraftEcosystem validates registry structure, checkout layout, mod IDs, targets, guides and pinned sources. Add -CheckJars after packaging every consumer target. -Profiles checks the matching installed profile (26.1.2 on either loader or 26.3 Fabric) by declared identity and SHA-512 against build and receipt. -RequireEvidence rejects stale and untested checks. A health row describes only its named check.

## Interrupted actions

For [stateful features](../skills/minecraft-state-lifecycle/SKILL.md), start with one counterexample and one valid retry. Record the case ID, expected failure on the broken sequence, assertion, elapsed time and any path bypassed. Inspect test counts and named completion markers. Distinguish a simulated event from an actual transfer, a handler call from a client gesture, and decoding saved data from reopening a world. Mark checks run against uncommitted files as local iteration and identify the files.

Workshop's `./scripts/test_brush.ps1 -Loader Fabric -TravelOnly` runs the travel and reconnect checks without the art comparison. Repeat with NeoForge for loader-specific behavior. Use the protected ScriptedClient launcher. The Workshop runner currently requires 26.1.2. Reserve it for explicit requests. The multiplayer Workshop GameTest reopens its on-disk journal with two live players. The Frenchies delivery case reloads player data, while FloraFauna partial recovery restores its husk from serialized block data.

## Evidence

Wrap an existing self-checking command. A failing command must throw or exit nonzero. The wrapper refuses dirty participating checkouts and changed revisions during the check. Results are local under `.tmp/ecosystem/<target>/`. Each result names its project revisions, contract digest and time. A missing result is UNTESTED. A changed revision, dirty tree or changed contract is STALE. A new run supersedes the last result for the same scenario, Minecraft target and loader.

```powershell
./Invoke-EcosystemCheck.ps1 -Scenario build-hammer -Loader neoforge -Run {
    ./Invoke-MinecraftCheck.ps1 -Checkout ../hammer/main -Kind Build -Run {
        ./gradlew.bat :26.3-fabric:test :26.3-fabric:assemble -PskipPlaytestSync
    }
}
```

Use the same wrapper with the following scenario names and a ScriptedClient launcher. Lock every source-built checkout, use matching jars from the registered branches and verify the mouse guard. Verify actual loaded versions before interpreting a pass.

| Scenario | Runner |
| --- | --- |
| companions | FloraFauna scripts/test_dev_world.ps1 -Scenario companions -DevMods all -SourceWorld <closed-save> |
| shared-wheels | Hammer scripts/test_hammer.ps1 -Scenario shared-wheels -WorkshopJar <matching-jar> -SourceWorld <closed-save> |
| building-tools | Workshop scripts/test_brush.ps1 -Ecosystem -Loader Fabric or NeoForge |
| brush-studio | Workshop scripts/test_brush.ps1 with the selected loader |

Run headless GameTests for world changes. For transfer changes include the [item custody checks](../skills/minecraft-item-custody/SKILL.md). Only packaged, matching provider versions support a compatibility claim. Keep captures, saves and local settings outside Git.

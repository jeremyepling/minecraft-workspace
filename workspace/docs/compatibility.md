# Compatibility

Read target directories and loader metadata in each checkout. Test matching game and loader pairs. Each standalone mod must load on its own with its declared platform dependencies. A combined launch must prove the loaded IDs before exercising a relationship. Keep a provider’s exact version and target with the evidence. A successful compile cannot establish runtime compatibility.

FloraFauna’s `-PdevMods=all` and Invoke-ModSet include all four standalone mods. Use `-CoreDir`, `-WorkshopDir`, `-HammerDir` and `-FrenchiesDir` for worktrees. The full NeoForge profile suffix is `builders-workshop-frenchies-hammer`. Previous saves stay where they are. Pass a closed save to the disposable runner to test an upgrade. Do not modify the original. The five-mod control check adds Wands from its playtest branch. See [controls](decisions/003-shared-controls.md).

For a direct scripted integration run, use the installed workspace launcher. Select one scenario or omit the scenario to include both the companion and shared wheel checks.

```powershell
./Invoke-ModSet.ps1 -Target 26.3 -Loader fabric -Task testIntegrations -Scenario companions -WorkshopDir ../builders-workshop/worktrees/example
```

Clean checkouts run at their pinned revisions in temporary worktrees. Any checkout with local edits stays locked in place to include those edits. Check the printed evidence directory for the archived logs. Direct tests do not count as a merge preflight. For `runGameTestServer` and `runClient`, the selected FloraFauna checkout still owns its outputs and saves. Only clean companions move into private worktrees. Use `-UseSourceCheckouts` for those two tasks when debugging the in-place composite build. All writable outputs retain checkout locks. `assembleDevMods` and dry runs retain the original paths.

Use [the compatibility workflow](../skills/minecraft-mod-compatibility/SKILL.md) for specific providers. AE2, Refined Storage and Sophisticated Backpacks have distinct platform support in Wands. Block & Brush’s provider contract is a design for future adapters.

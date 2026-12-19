# Coordinated releases

Use [release inventory](../skills/minecraft-release-maintenance/SKILL.md) to compare supported targets. Run the affected build matrix, verify standalone startup, then exercise each affected relation. Verify pins against the actual toolkit commit first. Publish that commit before a consumer references it. For a staged integration, keep the optional protocol compatible during the interval between merges.

## Main patch and local builds

After the [version checks](testing.md) and feature publication for a standalone mod, run `./Build-PlaytestMod.ps1 builders-workshop -MergeFrom feature/example` from the installed workspace with the actual mod and branch. This fast-forwards clean main, increments the patch locally for shipped changes and builds and installs 26.3 Fabric. Push main with the patch in the same push, then verify the remote. For a retry after the merge, omit `-MergeFrom`. Relay an optional wider-test reminder once when printed. That reminder covers additional gameplay suites beyond the checks required for the changed feature. After a successful requested multi-version gameplay pass, run `python -B ../../workspace/tools/versioning/bump_patch.py --record-wide-check` from the mod's main checkout.

The reminder counts local automatic gameplay patches per repository in Git local config. It starts at the first tracked merge and suggests a wider check after five patches or 14 days with changes, at most once a week. It launches no work. A normal rebuild or CI pass does not reset it.

Each standalone mod pins the same [patch action](../tools/versioning/action.yml) in `.github/workflows/main-patch.yml`. On a push to main, it compares the two trees for changes in runtime sources, generated assets, loader and version inputs, Gradle files and toolkit pins. One push can include multiple commits. Documentation, workflow and test-only pushes leave the version alone. An intentional higher `mod_version` in the same push takes precedence.

The action commits only the root `gradle.properties` with a `Minecraft-Patch-For` trailer for the triggering SHA. Re-running the job skips a completed push. Concurrent jobs retry on the latest main with a regular fast-forward push. The action never creates tags or publishes downloads. Grant contents write only on the main push workflow. To change the shared action, test and publish this workspace first, then update the four pinned action SHAs together.

1. Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request. Use the local workflow above. The hosted action covers direct pushes that bypass it. Always report the version actually packaged.
2. Run `./Build-PlaytestMod.ps1 builders-workshop` from the installed workspace, substituting the affected project key. Check each Playtest ready line. A Git push by itself cannot install local jars.
3. Run `./Get-MinecraftHealth.ps1 -Profiles` for 26.3 Fabric. When all profiles are requested, package with `-AllProfiles` and verify each 26.1.2 profile using an explicit target and loader. Wands stays on 26.1.2.
4. For an existing local export with unchanged pins, use the command below with matching version, loader and profile. It updates the four owned overrides by ID, backs up the original and leaves saves outside the archive. Use the full interactive refresh for changes to pins or loader settings.

```powershell
python -B tools/playtest/refresh_local_mods.py --pack "builds/playtest-profiles/26.3 Fabric.mrpack" --profile "$env:APPDATA/ModrinthApp/profiles/26.3 Fabric" --minecraft 26.3 --loader fabric --backup-dir .tmp/pack-backups
```

A stale or queued installation needs verification after the launcher releases the jar. Keep user preferences, personal worlds and exports local. Use the explicit refresh command to rebuild archives. Historical 1.21.11 remains separate. Do not infer a publication or upstream PR from a modpack refresh.

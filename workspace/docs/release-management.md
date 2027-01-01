# Coordinated releases

Start a standalone release with the [Workbench readiness report](release-readiness.md) and [README and marketing workflow](release-marketing.md). Keep the previous shipped revision and proposed candidate separate from automatic local patch increments.

Use [release inventory](../skills/minecraft-release-maintenance/SKILL.md) to compare supported targets. Run the affected build matrix, verify standalone startup, then exercise each affected relation. Verify pins against the actual toolkit commit first. Publish that commit before a consumer references it. For a staged integration, keep the optional protocol compatible during the interval between merges.

## Minecraft patch support

Run the [maintenance inventory](../skills/minecraft-release-maintenance/SKILL.md) from the installed workspace.

```powershell
$inventory = './skills/minecraft-release-maintenance/scripts/Get-ReleaseInventory.ps1'
$plan = & $inventory -PolicyOnly | ConvertFrom-Json
$plan.repositories | Select-Object mod, buildTargets, patchActions
# After preparing and committing both replacement loaders in an isolated feature worktree
& $inventory -ApplyCheckout ../hammer/worktrees/latest-patch
```

For each maintained modern major.minor line, build only the greatest numeric patch marked `release` in [Mojang's manifest](https://piston-meta.mojang.com/mc/game/version_manifest_v2.json). A two-part release has patch zero. Snapshots, pre-releases and release candidates never retire a stable target. The pre-year-numbered 1.21.1 compatibility line stays pinned. This policy governs Minecraft targets independently of the mod version increment below.

At release, take superseded targets out of Stonecutter, CI, publishing, parity and test-world selection. The script moves tracked target inputs into `retired-targets/<game>/` outside the build and records the first stable successor and its release time. Run the same command on a clean feature worktree when the record expires. It checks the record against Mojang again and deletes only the retired tracked inputs. Review, verify and publish the diff each time. The script never commits, removes branches, edits profiles or migrates saves.

The deadline is one calendar month after that first successor's UTC release time, clamped to the last day of a shorter month. A later release cannot extend it. For example, 26.4 left the matrix with 26.4.1 on December 17, 2026 at 14:36:40 UTC. Its retained files expire January 17, 2027 at 14:36:40 UTC.

## GitHub checks

FloraFauna, Hammer and Frenchies pin the reusable build, prerelease and production workflows to one published Minecraft workspace commit on main. Update all three callers in each mod together. The release workflows call the build at their own revision and load its [publishing action](https://github.com/jeremyepling/minecraft-workspace/blob/main/publishing/README.md) from the same commit. Keep the caller's release approvals, environment secrets and manual triggers intact. Run the CI and publishing unit suites, then verify the caller matrices and artifact metadata before changing pins. Workflow migration does not dispatch a release.

Hammer, Frenchies, FloraFauna and Block & Brush run their hosted matrices on main and numbered Minecraft branches, on pull requests, and on manual dispatch. The existing tag and manual release workflows keep their own behavior. Ordinary feature pushes use local verification until a PR opens or the change lands on main. Select **Run workflow** on the desired branch to request an earlier hosted build.

Changes confined to root Markdown, root reStructuredText or `docs/` skip automatic checks and the main patch job. Mixed changes still qualify. On a PR the filter considers the whole PR diff. A documentation update to a PR that already includes code can still qualify.

On main, the [merge check](../tools/ci_scope/merged_tree.py) looks for a successful full PR run of the same workflow from this repository. Its run name identifies the tested GitHub merge commit. The commit's parents must be the previous main and the PR head, and its tree must equal the tree that landed. The job summary links to the original artifacts. Direct pushes, changed inputs, fork PRs, draft runs, failed checks, missing metadata and manual reruns get fresh checks. Frenchies checks the build and optional integrations independently. Main patch versioning remains separate.

Keep the action pinned to a published workspace SHA across all five matrix workflows. Run `python -B -m unittest discover -s workspace/tests -p test_ci_scope.py` in the configuration checkout when changing the check. Validate caller YAML with actionlint.

## Main patch and local builds

After the [version checks](testing.md) for a standalone mod, run `./Build-PlaytestMod.ps1 builders-workshop -MergeFrom feature/example` from the installed workspace with the actual mod and branch. This fast-forwards clean main, increments the patch locally for shipped changes and builds 1.21.1 NeoForge. Integration Preview reconciles the verified archive after publication. Push main with the patch in the same push, then verify the remote. For a retry after the merge, omit `-MergeFrom`. Relay an optional wider-test reminder once when printed. That reminder covers additional gameplay suites beyond the checks required for the changed feature. After a successful requested multi-version gameplay pass, run `python -B ../../workspace/tools/versioning/bump_patch.py --record-wide-check` from the mod's main checkout.

The reminder counts local automatic gameplay patches per repository in Git local config. It starts at the first tracked merge and suggests a wider check after five patches or 14 days with changes, at most once a week. It launches no work. A normal rebuild or CI pass does not reset it.

Each standalone mod pins the same [patch action](../tools/versioning/action.yml) in `.github/workflows/main-patch.yml`. On a push to main, it compares the two trees for changes in runtime sources, generated assets, loader and version inputs, Gradle files and toolkit pins. One push can include multiple commits. Documentation, workflow and test-only pushes leave the version alone. An intentional higher `mod_version` in the same push takes precedence.

The action commits only the root `gradle.properties` with a `Minecraft-Patch-For` trailer for the triggering SHA. Re-running the job skips a completed push. Concurrent jobs retry on the latest main with a regular fast-forward push. The action never creates tags or publishes downloads. Grant contents write only on the main push workflow. To change the shared action, test and publish this workspace first, then update the four pinned action SHAs together.

1. Never wait for GitHub Actions, including Main patch, before merging, packaging, starting another change or reporting completion. Verify pushes by remote commit. Report CI failures with the repository, commit, failed job and run link, then leave fixes for Jeremy to request. Use the local workflow above. The hosted action covers direct pushes that bypass it. Always report the version actually packaged.
2. Run `./Build-PlaytestMod.ps1 builders-workshop` from the installed workspace, substituting the affected project key. Check each Playtest ready line. A Git push by itself cannot install local jars.
3. Run `./Get-MinecraftHealth.ps1 -Profiles` for 1.21.1 NeoForge. When all profiles are requested, package with `-AllProfiles` and verify each 26.1.2 profile using an explicit target and loader. Check 26.3 Fabric explicitly for the four gameplay mods and Brine.
4. For an existing local export with unchanged pins, use the command below with matching version, loader and profile. It updates the four owned overrides by ID, backs up the original and leaves saves outside the archive. Use the full interactive refresh for changes to pins or loader settings.

```powershell
python -B tools/playtest/refresh_local_mods.py --pack "builds/playtest-profiles/26.3 Fabric.mrpack" --profile "$env:APPDATA/ModrinthApp/profiles/26.3 Fabric" --minecraft 26.3 --loader fabric --backup-dir .tmp/pack-backups
```

A stale or queued installation needs verification after the launcher releases the jar. Keep user preferences, personal worlds and exports local. Use the explicit refresh command to rebuild archives. Historical 1.21.11 remains separate. Do not infer a publication or upstream PR from a modpack refresh.

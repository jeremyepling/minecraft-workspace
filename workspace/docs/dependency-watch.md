# Dependency watch

Run from the installed workspace. The first command reads local pins and cached comparisons. The second requests public release metadata for the four standalone checkouts. The third refreshes only the Frenchies report.

```powershell
python -B tools/workbench.py dependencies
python -B tools/workbench.py dependencies --refresh
python -B tools/workbench.py dependencies --mod frenchies --refresh
```

The watch lists each active target in the four standalone main checkouts. It reads target Gradle properties, Fabric Loader defaults in Gradle scripts, the LambDynamicLights API and the Frenchies provider matrix. The [release report](release-readiness.md) includes these findings. No command edits a checkout, installs jars or contacts upstream maintainers.

## Choosing versions

The dashboard's Dependencies view, CLI and read-only `minecraft_dependencies` report distinguish four values for NeoForge, Fabric Loader and Fabric API.

| Field | Meaning |
| --- | --- |
| `minimum` | Inclusive lower bound from `neo_version_range`, `fabric_loader_min_version` or `fabric_api_min_version`. Expand the row for the full `supported` constraint and its source. Legacy Fabric templates use the development pin as their floor. |
| `development` | Configured Gradle pin, also available as `installed` for existing callers. |
| `tested` | Latest recorded successful run by log time, including loaded versions, revision, named check, timestamp, evidence path and SHA-256. Empty until a run is recorded. Historical results have `current=false`. |
| `candidate` | Upstream selection from the latest valid metadata refresh. |

Keep the minimum at the oldest version the mod supports. Raise it when required APIs or a reproduced incompatibility demand the change. Review candidates during routine dependency maintenance. Exercise the development pins during iteration and check the minimum combination and newest compatible versions when changing support or preparing a release. Record each runtime separately, including both Fabric versions together. A passed check covers the named scenario and combination only. See [runtime compatibility](compatibility.md).

## Recording a runtime

Keep a closed, single-run log outside disposable worktrees. Preserve its last-write time when archiving. Confirm the named check succeeded on the exact clean commit, then pass that full SHA, even if main has since advanced. For example, immediately after the check on a clean feature checkout, run the following from the installed workspace with the actual evidence path and check name.

```powershell
$sha = git -C ../frenchies/worktrees/loader-support rev-parse HEAD
python -B tools/workbench.py dependency-tested --mod frenchies --target 26.3-fabric --revision $sha --check "Frenchies GameTests" --evidence .workbench/logs/frenchies-26.3-fabric.log --passed
python -B tools/workbench.py dependencies --mod frenchies
python -B tools/workbench.py dependency-history --mod frenchies --target 26.3-fabric
python -B tools/workbench.py refresh
```

The importer checks that the commit and target exist and that the log postdates the commit. The operator confirms the log's connection to that commit with `--passed`. It reads the game, loader, Fabric API when applicable, selected mod ID and positive required GameTest count from the log. For a successful pack check, supply a unique literal completion message such as `--success-marker "FRENCHIES_PACK_FIXTURE VERIFY PASS"` in place of the GameTest count. Optional `--loader` and `--api` assertions must match the observations. Keep the original log for review. The local history stores its digest and path, and importing identical bytes twice for the same mod leaves the original receipt intact.

Runtime history survives metadata expiry. Refreshing candidates cannot record a test, and recording a run leaves candidate comparisons and their approvals unchanged. A feature commit that landed before a version bump remains historical on the new revision.

## Comparing upstream releases

Each refresh shares requests across targets, with five workers, a 10-second socket timeout and a 12 MB response limit. Each clean checkout gets an atomic JSON report under `.workbench/dependencies/`. Cached comparisons expire after 24 hours or a change to the revision or pin inventory. Rerun with `--refresh` to retry a failed feed.

| Status | Meaning |
| --- | --- |
| PASS | The pin matches the selected release. |
| REVIEW | Compare the candidate with the configured pin. This also covers manual lookups, compile fallbacks and missing exact provider matches. |
| BLOCKED | A checkout is dirty, missing or unreadable, a required pin or feed is unavailable, or the cache could not be written. |
| UNKNOWN | No current comparison is cached. |

## Reading candidates

- Fabric Meta supplies stable Loader versions for each game. Fabric API Maven versions must have the exact game suffix. NeoForge uses the game-specific Maven version prefix. NeoForge prefers stable builds and shows a beta when no stable build exists.
- The public Maven feeds for Curios, LambDynamicLights, Waystones, Balm and Shogi prefer an exact game label. When only the pinned game line exists, the comparison stays within that line. Cardinal Components comparisons stay within the pinned major and minor because the Maven identifiers omit the game. Check the declared game ranges and required classifiers before updating.
- Modrinth candidates must declare the game and loader. The latest published release takes priority over prereleases. Compare version IDs for Modrinth Maven pins. Inspect the supplied coordinate and source before changing anything. An alternate candidate may be older than the configured build.
- CurseForge file IDs and unmapped Maven coordinates require manual review. The watch uses no API keys. Frenchies compile-only dependencies retain their scope and any fallback game. An absent runtime pin supplies no evidence of provider support.

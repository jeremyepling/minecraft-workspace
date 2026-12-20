# Dependency watch

Run from the installed workspace. The first command reads local pins and cached comparisons. The second requests public release metadata for the four standalone checkouts. The third refreshes only the Frenchies report.

```powershell
python -B tools/workbench.py dependencies
python -B tools/workbench.py dependencies --refresh
python -B tools/workbench.py dependencies --mod frenchies --refresh
```

The watch lists each active target in the four standalone main checkouts. It reads target Gradle properties, Fabric Loader defaults in Gradle scripts, the LambDynamicLights API and the Frenchies provider matrix. An installed value is the configured build pin. Check the loaded jars separately before claiming [runtime compatibility](compatibility.md). The [release report](release-readiness.md) includes these findings. No command edits a checkout, installs jars or contacts upstream maintainers.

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

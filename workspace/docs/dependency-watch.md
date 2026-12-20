# Dependency watch

Run from the installed workspace. The first command reads local pins and cached comparisons. The second requests public release metadata for the five registered checkouts. The third updates only Building Wands.

```powershell
python -B tools/workbench.py dependencies
python -B tools/workbench.py dependencies --refresh
python -B tools/workbench.py dependencies --mod wands --refresh
```

The watch lists each active target in the four standalone main checkouts and Wands playtest. It reads target Gradle properties, Fabric Loader defaults in Gradle scripts, Wands dependency coordinates and the Frenchies provider matrix. An installed value is the configured build pin. Check the loaded jars separately before claiming [runtime compatibility](compatibility.md). No command edits a checkout, installs jars or contacts upstream maintainers.

Each refresh shares requests across targets, with five workers, a 10-second socket timeout and a 12 MB response limit. Each clean checkout gets an atomic JSON report under `.workbench/dependencies/`. Cached comparisons expire after 24 hours or a change to the revision or pin inventory. Rerun with `--refresh` to retry a failed feed.

| Status | Meaning |
| --- | --- |
| PASS | The pin matches the selected release, or the first-stable watch is still waiting. |
| REVIEW | Compare the candidate with the configured pin. This also covers manual lookups, compile fallbacks and missing exact provider matches. |
| BLOCKED | A checkout is dirty, missing or unreadable, a required pin or feed is unavailable, or the cache could not be written. |
| UNKNOWN | No current comparison is cached. |

## Reading candidates

- Fabric Meta supplies stable Loader versions for each game. Fabric API Maven versions must have the exact game suffix. Forge and NeoForge use the game-specific Maven version prefix. NeoForge prefers stable builds and shows a beta when no stable build exists.
- For Wands, a separate watch looks for the first numeric NeoForge `26.4.0.*` release. A beta or a 26.4.1 release cannot trigger it. Once triggered, check [nicguzzo/wands main](https://github.com/nicguzzo/wands/tree/main) and [upstream #165](https://github.com/nicguzzo/wands/pull/165) before deciding on follow-up.
- Modrinth candidates must declare the game and loader. The latest published release takes priority over prereleases. Compare version IDs for Modrinth Maven pins and version numbers for Cloth Config and Mod Menu. Inspect the supplied coordinate and source before changing anything. An alternate candidate may be older than the configured build.
- CurseForge file IDs and other Maven coordinates require manual review. The watch uses no API keys. Frenchies compile-only dependencies retain their scope and any fallback game. An absent runtime pin or empty Wands property supplies no evidence of provider support.

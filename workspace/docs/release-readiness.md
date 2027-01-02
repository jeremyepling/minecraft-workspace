# Standalone release readiness

Workbench checks local main for Hammer, Block & Brush, FloraFauna and Frenchies. The **Release readiness** section of **Delivery** and `minecraft_release` tool use the same evidence. A report has no upload, push or publishing side effects.

From the installed workspace, run the first command for all four or select a candidate. Export creates a new local directory per request under `.workbench/releases/<mod>/<revision>/`. It contains `readiness.json` and a [marketing draft](release-marketing.md) with the release range, player-facing copy, guides, shot list and evidence references. Supply the previous shipped commit or tag to avoid including unrelated history.

```powershell
python -B tools/workbench.py release
python -B tools/workbench.py release --mod hammer --export --base <previous-release>
python -B tools/workbench.py release --mod hammer --strict
```

**BLOCKED** means an input is unusable, an observed check failed, or the current complete build or its artifacts are missing. **REVIEW** marks missing or stale evidence, proposed dependency changes, uncovered checks or open editorial review. **READY** means the local checks below have passed or been reviewed within their stated scope. The strict option exits nonzero unless all selected mods are ready.

| Area | Evidence |
| --- | --- |
| Inputs and builds | Clean registered primary revision, layout, current target matrix, latest per-target parity outcomes and a matching Full build from the queue or a sealed direct check. Each cached jar must have the expected filename, mod ID and SHA-512. |
| Gameplay | Generated actions, two-player save and restart, and a live two-player GameTest where registered. Frenchies uses its standalone endurance restart. Inspect named cases and the [watch](regression-watch.md) gaps. |
| Compatibility | Check every applicable version and loader in the [integration matrix](workbench.md#integration-checks). Missing receipts require review. A failed or blocked check blocks the report. |
| Dependencies | [Refresh the local inventory](dependency-watch.md). Distinguish an available update from a verified runtime. |
| Marketing | [Audit copy, media and guides](release-marketing.md) against the candidate. Keep unresolved links, installation support and footage provenance visible. |
| Alerts | Inspect priority-zero maintenance findings, including current failures and baseline regressions. |

A READY export also writes a [production tag record](release-binding.md). Only this minimized record belongs in a release tag. Keep the full readiness report, draft and private evidence on the PC. A release check never creates a tag or publishes an artifact.

## Packaged server restart

For Frenchies, read the **packagedServers** entry on the Frenchies release page in **Delivery**. Use the [runner instructions](https://github.com/jeremyepling/frenchies/blob/main/docs/testing.md) or download the eight `server-<target>` artifacts from the Build workflow at the candidate SHA. After a clean Full build with verified archives, import the actual JSON files from an isolated results folder.

```powershell
$receipts = (Get-ChildItem C:/test/frenchies-results -Recurse -File -Filter server.json).FullName
python -B tools/workbench.py server-record frenchies @receipts
python -B tools/workbench.py release --mod frenchies
python -B tools/workbench.py refresh
```

The release view counts each target once. A missing receipt needs review. A different revision, loader, Fabric API, artifact name, SHA-512 or reopened entity ID cannot satisfy the check. A hosted artifact built with different bytes requires a local replay against the pinned jar. Preserve failed attempts and report unresolved failures even if a local replay passes.

Use a separate pack report for the pack version, distributed server files, shipped overrides, any changes and whether a client connected to a dedicated server. Benchmark comparisons need a matched baseline, sample counts, median and p95 server tick time, entity and chunk counts, and heap snapshots. Link the raw run and record any competing machine load. Keep performance observations specific to the measured setup.

## Record decisions

Have the release editor prepare copy and the release reviewer assess the evidence. The coordinator records actual decisions. Use the full revision from the report. Editorial approval covers the current README and media review. It cannot clear a missing file, unreadable checkout or technical failure. Record `changes` to supersede a previous approval.

```powershell
python -B tools/workbench.py release-review hammer <revision> approved --reviewer "<reviewer>" --note "<claims checked and footage reviewed>"
python -B tools/workbench.py release-review hammer <revision> approved --area dependencies --evidence <reviewKey> --reviewer "<reviewer>" --note "<tested pins and reason to retain them>"
python -B tools/workbench.py release-review hammer <revision> changes --area watch --evidence <reviewKey> --reviewer "<reviewer>" --note "<missing case and expected assertion>"
```

Review a dependency candidate or a completed watch's flagged gaps against the actual change. Use the corresponding gate's `reviewKey` and cite the matching evidence. An altered candidate set, new watch attempt or changed revision invalidates the previous decision. The original findings stay in the report. Approval never supplies missing runtime evidence. Do not approve a check that still needs execution.

A focused watch leaves full release coverage outstanding. Use the [version workflow](release-management.md) for the actual release, inspect current hosted CI separately and check the applicable manual or client cases. Workbench does not issue tags or releases.

## Marketing plan check

The marketingPlan row checks for a nonempty local plan with a completed receipt matching this mod and exact revision. Missing or outdated plans show REVIEW. The check never launches a client, produces a film, reads OneDrive or starts outreach. It runs independently of editorial review. Use [Prepare marketing](release-marketing.md#prepare-marketing) as a separate pre-release task. A present plan can still have missing footage.

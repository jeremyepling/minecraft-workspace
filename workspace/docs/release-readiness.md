# Standalone release readiness

Workbench checks local main for Hammer, Builder's Workshop, FloraFauna and Frenchies. The **Releases** dashboard and `minecraft_release` tool use the same evidence. A report has no upload, push or publishing side effects.

From the installed workspace, run the first command for all four or select a candidate. Export creates a new local directory per request under `.workbench/releases/<mod>/<revision>/`. It contains `readiness.json` and a [marketing draft](release-marketing.md) with the release range, player-facing copy, guides, shot list and evidence references. Supply the previous shipped commit or tag to avoid including unrelated history.

```powershell
python -B tools/workbench.py release
python -B tools/workbench.py release --mod hammer --export --base <previous-release>
python -B tools/workbench.py release --mod hammer --strict
```

**BLOCKED** means an input is unusable, an observed check failed, or the current complete build or its artifacts are missing. **REVIEW** marks missing or stale evidence, proposed dependency changes, uncovered checks or open editorial review. **READY** means the local checks below have passed or been reviewed within their stated scope. The strict option exits nonzero unless all selected mods are ready.

| Area | Evidence |
| --- | --- |
| Inputs and builds | Clean registered primary revision, layout, current target matrix, latest per-target parity outcomes and a complete matching queue build. Each cached jar must have the expected filename, mod ID and SHA-512. |
| Gameplay | Generated actions, two-player save and restart, and a live two-player GameTest where registered. Frenchies uses its standalone endurance restart. Inspect named cases and the [watch](regression-watch.md) gaps. |
| Compatibility | Current receipts for registered scenarios among the four standalone mods. One current pass per scenario is a minimum. A current failure blocks the report. Check every relevant target and loaded provider before claiming support. Use the [guarded scenario workflow](testing.md). |
| Dependencies | [Refresh the local inventory](dependency-watch.md). Distinguish an available update from a verified runtime. |
| Marketing | [Audit copy, media and guides](release-marketing.md) against the candidate. Keep unresolved links, installation support and footage provenance visible. |
| Alerts | Inspect priority-zero maintenance findings, including current failures and baseline regressions. |

## Record decisions

Have the release editor prepare copy and the release reviewer assess the evidence. The coordinator records actual decisions. Use the full revision from the report. Editorial approval covers the current README and media review. It cannot clear a missing file, unreadable checkout or technical failure. Record `changes` to supersede a previous approval.

```powershell
python -B tools/workbench.py release-review hammer <revision> approved --reviewer "<reviewer>" --note "<claims checked and footage reviewed>"
python -B tools/workbench.py release-review hammer <revision> approved --area dependencies --evidence <reviewKey> --reviewer "<reviewer>" --note "<tested pins and reason to retain them>"
python -B tools/workbench.py release-review hammer <revision> changes --area watch --evidence <reviewKey> --reviewer "<reviewer>" --note "<missing case and expected assertion>"
```

Review a dependency candidate or a completed watch's flagged gaps against the actual change. Use the corresponding gate's `reviewKey` and cite the matching evidence. An altered candidate set, new watch attempt or changed revision invalidates the previous decision. The original findings stay in the report. Approval never supplies missing runtime evidence. Do not approve a check that still needs execution.

A focused watch leaves full release coverage outstanding. Use the [version workflow](release-management.md) for the actual release, inspect current hosted CI separately and check the applicable manual or client cases. Workbench does not issue tags or releases.

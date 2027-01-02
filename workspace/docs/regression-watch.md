# Regression watch

Workbench runs [affected provider and companion checks](workbench.md#change-driven-integration-checks) on Full feature submission and before local merges. Consult their results alongside the headless watch.

Run these commands from the installed workspace with PowerShell 7, Python, the Gradle toolchains and a configured Field Day runtime. Put JDK 25 java and javac on the scheduled account's PATH. The multiplayer wrapper checks JAVA_HOME and then searches PATH for JDK 25.

```powershell
python -B tools/workbench.py watch
python -B tools/workbench.py watch --run --offline
python -B tools/workbench.py watch --mod hammer --full --run
python -B tools/workbench.py watch --mod hammer --run --retry
```

The preview reads local main checkouts and Workbench history. It creates no queue entries or files. Use --run for a daily check. Read each item's status and gaps in the returned JSON. The command reports individual blockers in that JSON and can continue with the other mods. Use --offline to pass Gradle's offline option to Full parity, multiplayer and endurance. Missing cached dependencies can block the run.

The first run establishes a baseline for each standalone mod. Later runs compare all changes since the most recent completed suite, including any intervening patch commits. A failed attempt never advances this comparison point. The preview lists ignored paths. A change confined to documentation, guide media, GitHub workflow YAML or the mod version inherits the previous result and its gaps. The inherited field identifies the tested revision. A first baseline still requires the whole suite.

## Incremental nightly coverage

Preview with `python -B tools/workbench_nightly.py` from the installed workspace. Adding `--run` starts local offline checks and writes a private `nightly` receipt in Workbench history. Preview scheduling separately with `./Enable-WorkbenchNightly.ps1 -WhatIf`. When authorized, running that script without flags registers one limited user task at 00:30 local time. Use `-Disable` to remove it. Missed starts do not run the next day. An exclusive lock prevents overlap. Keep the existing 3 AM read-only retrospective separate.

* Each clean standalone main runs the headless suite below when source, fixture, regression or runner inputs change. Reuse requires the latest clean parity and intact required artifacts. A failed or interrupted watch requires inspection and an explicit watch retry. Preserve REVIEW gaps.
* The registered integration matrix supplies broader cross-version gameplay through provider controls, lighting and combined companion scenarios. Check supported cells on both loaders, verify logs and skip unchanged passes. An unavailable provider stays visible. Investigate failures before retrying. Additional unregistered gameplay, benchmarks and manual observations remain separate.
* Riverside runs only the registered offline pack, knowledge and guide-navigation tests in disposable archives with both pinned tools. The nightly task never launches Riverside, promotes a build, exports a pack, installs a profile or triggers a repair. The separate promotion checks still apply.
* No third-party modpack is scheduled. Release preparation alone never authorizes one. Leave Actions enabled and reserve hosted investigation and alerts for the 3 AM review. No nightly result waives exact release checks.

## Reusing checks

The automatic watch looks for the latest clean passing parity run covering the requested targets. It compares Git trees with renames disabled, including deletions. Only root Markdown and reStructuredText, supported documentation and media under docs, and YAML directly in .github/workflows may differ between a parity receipt and the requested tree. Changed Gradle properties prevent cross-revision parity reuse. A newer failure, interrupted attempt, missing JUnit counts or conflicting pending job prevents reuse. The preview's `reuse` field names the source parity ID and commit. No new parity pass or release artifact is recorded.

A restart selects Full parity because its private server needs the 26.3 Fabric build. It also requires a matching main queue job with the exact build specification and intact 26.3 Fabric jar. Other gameplay steps still run. Explicit `--full` and `--retry` requests bypass automatic parity selection when scheduling a new attempt. The existing rule for a completed full watch on the same commit still applies.

Installing a new [permanent regression](regression-cases.md) schedules its mod's exploration even on unchanged main. When only the cases changed, the watch reuses previous coverage and runs exploration alone. A case failure stops that mod before random inputs run. Its receipt is separate from seeded results.

## What triggers a long run

The headless watch checks committed local main revisions when explicitly invoked. A preview lists planned checks, the reason and any coverage gaps. Editing a file, viewing the dashboard or refreshing metadata does not launch tests. Hosted GitHub push and pull request workflows are independent.

| Change since the last completed run | Automatic work |
| --- | --- |
| Same revision | Return the prior attempt. Failed or interrupted attempts need inspection and explicit retry. |
| Only documentation, guide media, workflow YAML or a mod version increment | Record inheritance without a Gradle launch. No new release evidence is created. |
| Ordinary source, texture or resource change | 1.21.1 NeoForge JUnit, assembly and fixture compilation. Flag unmatched paths and unexecuted client cases for review. |
| Controls, pickup, brush or transfer behavior | Add the matching generated-action check where registered. |
| Ownership, saves, tool modes, storage or deliveries | Add applicable live multiplayer, station and two-player restarts, or Frenchies endurance. |
| Initial baseline, Gradle, target, provider or NeoForge-specific inputs, or explicit `--full` | Use the full suite below. A completed full attempt at the same revision is reused. |

Only the watch uses this path selection. Full cross-version verification before merging a standalone gameplay change remains required. See [release readiness](release-readiness.md) for the stricter release evidence. After a failure, inspect its log and use `--retry` for the affected mod. Include `--full` when retrying an explicitly widened suite.

## Full suite

Independent mods can build together. Each mod follows the steps below.

1. Reuse matching parity or dispatch a dedicated queue job for all declared targets. The guarded worker runs JUnit and packages the jars with profile sync disabled. Unrelated queue entries remain untouched.
2. Sixteen deterministic production logic explorations starting at seed 20261220 with 128 actions each.
3. Hammer, Block & Brush and FloraFauna run their two-player server GameTest on 26.3, then the station restart and two-player restart on private 26.3 Fabric saves using the queue artifact. The Block & Brush GameTest uses NeoForge.
4. Frenchies uses its own two-player 1.21.1 NeoForge endurance restart for 1600 ticks in place of step 3.

A single watcher lock prevents overlapping sweeps. The runner checks clean main inputs before and after each step and requires fresh matching receipts. A failure stops the affected mod. Check the evidence field for queue IDs, receipt IDs and logs. Runs append to local Workbench history. Additional logs live in .workbench/watch under the attempt ID. The watcher opens no clients, updates no profiles and performs no Git fetch, merge or publication.

PASS covers the listed suite only. REVIEW means the suite completed with remaining gaps, such as a suggested client scenario or an earlier incomplete attempt. UNKNOWN means no watch record exists. PENDING identifies new work or an attempt still in progress. BLOCKED requires inspection of the checkout or failure evidence. After an interruption, check for an active worker and inspect the queue before using --run --retry. The watcher will not recover another worker. A retry starts a fresh attempt and retains the original evidence. A completed revision is skipped on subsequent runs.

### Block & Brush performance checks

The regression plan and watch recommendations map measurement, coordinate hashing, surface selection, outlines and packet changes to specific fixtures. For a Benchmark recommendation, set `WORKSHOP_BENCHMARK=1` for the test process, filter by the named fixtures and use `--rerun-tasks`. Follow Block & Brush’s `docs/preview-performance.md` on matching baseline and candidate revisions. Compare median, p95 and terrain reads. Repeat an alert before attributing it to a change. Use protected matching client captures for rendering. Use BrushPacketsTest for byte budgets and round trips. Those checks do not measure network latency.

A daily build leaves opt-in timings in review. A successful Gradle test task alone does not establish benchmark results. The watch exposes candidate ownership when relevant and never dispatches cross-repository edits.

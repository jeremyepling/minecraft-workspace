# Regression watch

Run these commands from the installed workspace with PowerShell 7, Python, the Gradle toolchains and a configured Field Day runtime. Put JDK 25 java and javac on the scheduled account's PATH. The multiplayer wrapper checks JAVA_HOME and then searches PATH for JDK 25.

```powershell
python -B tools/workbench.py watch
python -B tools/workbench.py watch --run --offline
python -B tools/workbench.py watch --mod hammer --full --run
python -B tools/workbench.py watch --mod hammer --run --retry
```

The preview reads local main checkouts and Workbench history. It creates no queue entries or files. Use --run for a daily check. Read each item's status and gaps in the returned JSON. The command reports individual blockers in that JSON and can continue with the other mods. Use --offline to pass Gradle's offline option to Full parity, multiplayer and endurance. Missing cached dependencies can block the run.

The first run establishes a baseline for each standalone mod. Later runs compare all changes since the most recent completed suite, including any intervening patch commits. A failed attempt never advances this comparison point. An unchanged tree or changes confined to Markdown and reStructuredText at the root or under docs inherit the previous result and its gaps. The inherited field identifies the tested revision. On the first run the regression planner uses its normal main comparison for suggestions, and the watcher runs the whole suite even if the most recent commit only changed documentation.

## What triggers a long run

The scheduled task checks the committed local main revisions once daily. A preview lists planned checks, the reason and any coverage gaps. Editing a file, viewing the dashboard or refreshing metadata does not launch tests. Hosted GitHub push and pull request workflows are independent.

| Change since the last completed run | Automatic work |
| --- | --- |
| Same revision | Return the prior attempt. Failed or interrupted attempts need inspection and explicit retry. |
| Only documentation, guide media or a mod version increment | Record inheritance without a Gradle launch. No new release evidence is created. |
| Ordinary source, texture or resource change | 26.3 Fabric JUnit, assembly and fixture compilation. Flag unmatched paths and unexecuted client cases for review. |
| Controls, pickup, brush or transfer behavior | Add the matching generated-action check where registered. |
| Ownership, saves, tool modes, storage or deliveries | Add applicable live multiplayer, station and two-player restarts, or Frenchies endurance. |
| Initial baseline, Gradle, target, provider or NeoForge-specific inputs, or explicit `--full` | Use the full suite below. A completed full attempt at the same revision is reused. |

Only the watch uses this path selection. Full cross-version verification before merging a standalone gameplay change remains required. See [release readiness](release-readiness.md) for the stricter release evidence. After a failure, inspect its log and use `--retry` for the affected mod. Include `--full` when retrying an explicitly widened suite.

## Full suite

Independent mods can build together. Each mod follows the steps below.

1. Full parity through a dedicated queue job for all declared targets. The guarded worker runs JUnit and packages the jars with profile sync disabled. Only this new job is dispatched.
2. Sixteen deterministic production logic explorations starting at seed 20261220 with 128 actions each.
3. Hammer, Builder's Workshop and FloraFauna run their two-player server GameTest on 26.3, then the station restart and two-player restart on private 26.3 Fabric saves using the queue artifact. The Workshop GameTest uses NeoForge.
4. Frenchies uses its own two-player 1.21.1 NeoForge endurance restart for 1600 ticks in place of step 3.

A single watcher lock prevents overlapping sweeps. The runner checks clean main inputs before and after each step and requires fresh matching receipts. A failure stops the affected mod. Check the evidence field for queue IDs, receipt IDs and logs. Runs append to local Workbench history. Additional logs live in .workbench/watch under the attempt ID. The watcher opens no clients, updates no profiles and performs no Git fetch, merge or publication.

PASS covers the listed suite only. REVIEW means the suite completed with remaining gaps, such as a suggested client scenario or an earlier incomplete attempt. UNKNOWN means no watch record exists. PENDING identifies new work or an attempt still in progress. BLOCKED requires inspection of the checkout or failure evidence. After an interruption, check for an active worker and inspect the queue before using --run --retry. The watcher will not recover another worker. A retry starts a fresh attempt and retains the original evidence. A completed revision is skipped on subsequent runs.

### Workshop performance checks

The regression plan and watch recommendations map measurement, coordinate hashing, surface selection, outlines and packet changes to specific fixtures. For a Benchmark recommendation, set `WORKSHOP_BENCHMARK=1` for the test process, filter by the named fixtures and use `--rerun-tasks`. Follow Workshop’s `docs/preview-performance.md` on matching baseline and candidate revisions. Compare median, p95 and terrain reads. Repeat an alert before attributing it to a change. Use protected matching client captures for rendering. Use BrushPacketsTest for byte budgets and round trips. Those checks do not measure network latency.

A daily build leaves opt-in timings in review. A successful Gradle test task alone does not establish benchmark results. The watch exposes candidate ownership when relevant and never dispatches cross-repository edits.

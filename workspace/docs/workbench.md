# Minecraft Workbench

Workbench keeps feature decisions and test history on the development PC. Jeremy's Codex chat coordinates development. The local [queue](#scheduling-checks) dispatches parity builds, jar verification and private Field Day preparation. The workspace scripts own checkouts, build locks, client protection, verification and publishing. Workbench has no release authority.

## Source and delivery evidence

For a single-parent patch that increments only `mod_version`, open **Delivery** and select a candidate under **Release readiness** or run
`python -B tools/workbench.py maintenance --mod builders-workshop`. The
`patchEvidence` comparison lists builds by revision and target, parent integration
receipts and stale pins, runner inputs or missing evidence. Only archived Full
jobs with intact digests and the correct packaged identity and version qualify
for a JAR comparison. The entry names and contents must match apart from the
declared version. Missing archives leave the comparison incomplete. Source
passes never supply release, watch or merge approval.

## Roadmap

All four standalone mods share the registry, reporting, handoffs and save checks. Specialized scenarios vary by mod. Keep the first delivery in this repository so the installer can deploy it alongside the existing runners. Consider a separate UI repository when independent deployment is useful.

| Phase | Delivery | Acceptance check |
| --- | --- | --- |
| 1. Local history | First version available. SQLite event history, feature decisions, parity runs, ecosystem receipts and XML archive | Restart the tool, reimport evidence twice and retain both a failed run and its successful retry without duplicating files. |
| 2. Codex integration | First version available. Read-only local MCP tools for status, features, plans and history | Compare both plan scopes with the parity runner. Reject arbitrary commands and paths. |
| 3. Decision inbox | First version available. Searchable local snapshot with five views | Filter by project, inspect decisions, review older failures and distinguish missing evidence from stale evidence. |
| 4. Scheduling | First version available. Persistent queue, checkout scheduling, hash-verified artifacts, private worlds and explicit retries | Run two independent checks concurrently, serialize a conflicting writer and recover from an interrupted job. |
| 5. Triage and planning | First version available. [Failure history and regression plans](#failure-triage), two read-only roles and reviewed comparisons | Reproduce a saved failure, distinguish a broken fixture from broken gameplay and link the assertion to the original revision. |
| 6. Exploration | [Generate, reduce and replay](#sequence-exploration) action sequences for all four standalone mods | Replay a short deterministic counterexample and add it to the owning mod's suite. |
| 7. Persistence and multiplayer | Independent [two-player restarts](two-player.md) for all four mods and [single-session cases](#two-player-gametests) | Reopen a private save without rerunning setup. Verify the exact state and keep the closed archive unchanged. |
| 8. Visuals and performance | [Approved visual references and server benchmarks](#regression-baselines) | Detect a known visual change and compare repeated measurements under equivalent conditions. |
| 11. Feature orchestration | First version available. [Feature handoffs](#feature-handoffs) for the four standalone mods | Coordinate worktree, regression plan, build, verification and review. A changed revision invalidates open handoffs. |
| 12. Engineering knowledge | First version available. [Cross-chat recall](#engineering-knowledge) | Link a decision to durable evidence and retrieve it from a new process. Preserve earlier decisions when replacing a note. |
| 9. Additional execution hosts | Conditional on measurements. Compare model cost, machine time and successful delivery | Demonstrate a measurable improvement without weakening any verification or publication checks. |
| 10. Autonomous maintenance | [Dependency monitoring](dependency-watch.md), [automatic regressions](regression-watch.md) and [release readiness](release-readiness.md) available. | Identify changed pins and revisions, execute applicable checks and review player-facing materials. |
| 13. Interactive dashboard | Proposed. Interactive controls for the existing snapshot | Show a preview of an authorized action, record who initiated it and display its result. |

The queue delegates game launches to the guarded runners. Keep independent worlds for individual cases. Use a combined layout only for an explicit integration.

## Factory efficiency

In memory reports, `open` means completion is unknown. A missing terminal record becomes `interrupted` when the launcher has exited or its Windows process ID has been reused. Access denied and missing process IDs are inconclusive. A launcher return still needs a test receipt.

Use `python -B tools/workbench.py commit-trial --since 2026-12-25T03:00:00-05:00 --until 2026-12-26T03:00:00-05:00 --floor 8` to replay a free Windows commit floor in GiB. Supply timestamps with offsets. The start is inclusive and the end is exclusive. This observation uses the admission snapshot for ordinary checks without an active pack reservation. Waiting and completion samples cannot trigger a simulated pause. The report groups launcher outcomes, elapsed time and shared waits by kind. Compare the listed IDs with the actual test receipts. No job is delayed. A flagged start gives no estimate of the eventual wait or the memory a delay might have saved.

Open **Efficiency** in the refreshed dashboard for the last 30 days. Filter by project and expand a mod to inspect repeat runs, mixed outcomes, costs and delivery times. The read-only `minecraft_metrics` tool accepts optional `mod` and `days` arguments. Use the CLI for the same view.

```powershell
python -B tools/workbench.py metrics
python -B tools/workbench.py metrics --mod hammer --days 7
```

- **Build minutes** sum the elapsed time of finished local parity runs started in the window. This includes lock waits and concurrent builds can overlap. Direct and queued runs share one parity record. Repeat minutes count additional clean passes for an identical revision, scope and target set without an intervening completed failure. Review them before claiming savings.
- **JAR matches** compare different revisions on the same mod and target. Workbench uses the latest clean queued parity attempt for each revision and target and rehashes matching archives with SHA-512. Expand a mod to see job IDs and suites with a recorded pass on both revisions. The metrics command also lists receipt IDs. Equal bytes alone say nothing about provider, fixture or companion changes. These counts never skip checks or contribute to saved time.
- **Reuse** counts completed watches that inherited coverage or reused parity, once per attempt, and feature submissions with a parity receipt. See [watch selection](regression-watch.md#reusing-checks).
- **Inconsistent outcomes** identify checks to investigate. A mixed build may reflect an infrastructure failure. JUnit entries require the same named case and target to fail and later pass on a clean revision. Only fresh XML observed under the checkout lock contributes named tests. Older parity records retain build-level detail. Sequence, multiplayer and restart evidence are grouped separately. Use the receipt IDs to investigate.
- **Integration retries** appear under each participating mod when both a failure and a pass share the same integration key. Expand the mod to see the attempts in order. Match their IDs to folders under `.workbench/integrations`. A changed provider, renderer, runner or revision starts a separate group. A superseded checkout blocks further launches that depend on it. Open attempts and changes to pinned inputs do not count as mixed results.
- After a nonzero integration exit, Workbench keeps the exit code and combined output in the attempt history and local log. For a javac error pointing into the target's generated Stonecutter tree it also records the relative path, line and SHA-256 when readable. This is a sample taken after exit. Only a confirmed pin change produces SUPERSEDED. A failed pin lookup keeps FAIL and records the lookup problem separately.
- If SQLite is busy or locked, Workbench retries the receipt transaction up to twice. Before retrying a successful result it checks the pinned inputs, receipt hash and any archived phase logs again. A database retry never relaunches the game. Investigate a missing terminal record before scheduling a replay.
- **Lead time** starts at the first tracked feature event and ends at its first done event. Reopening a branch starts a new interval. Untracked ideas, features still in progress and release download dates are outside this measure.
- **Agent cost** starts unknown. When an actual charge is available, run `python -B tools/workbench.py record-cost --mod hammer --agent $role --reference $receiptId --usd $amount`. Supply a unique, nonsecret reference and USD to six decimal places. Repeating the same receipt is safe. Conflicting charges are rejected. The local ledger excludes unreported costs and does not guess token prices.

## Maintenance

Open **Dependencies** to compare current pins with cached upstream candidates. **Watch** records the headless checks run for each primary revision. **Delivery** summarizes release evidence and open decisions. **Marketing** audits README copy, guide links and showcase assets. See [release readiness](release-readiness.md) to export a candidate with a [player-facing draft](release-marketing.md). Only the explicit command or scheduled task runs checks.

Run `python -B tools/workbench.py maintenance` from the installed workspace, optionally with `--mod hammer`. The dashboard's **Maintenance** tab and Codex tool `minecraft_maintenance` derive the same ranked plan on every refresh or request. Each recommendation carries the primary revision, reason and, when available, an evidence ID and a command. Inspect the checkout and pending queue before running a recommendation.

Two-player restart recommendations include the previous passing receipt when its pinned 26.3 Fabric jar and the new jar differ only in the declared version. Workbench verifies both archived SHA-512 digests and compares the entries. Missing or damaged archives leave the recommendation unchanged. The previous run never satisfies the current version check.

Maintenance reads each mod's local retirement records and flags [expired Minecraft targets](release-management.md#minecraft-patch-support). Confirm the deadline against Mojang with the inventory command before cleanup.

Failures and unresolved comparisons come first. Missing builds, two-player restarts, generated actions, live GameTests, independent station checks and baseline gaps follow. A dirty checkout prompts inspection. Pending builds appear once. A different revision must earn its own results. These suggestions cover the registered scenarios. They do not establish full gameplay coverage across loaders. Planning has no scheduling, retry or publishing side effects.

## Background tasks on Windows

Use a windowless entry point for scheduled jobs. A hidden PowerShell window can flash at startup, and pythonw alone leaves console tools free to open their own windows. Workbench starts maintenance through pythonw and runs the child Python interpreter with CREATE_NO_WINDOW, standard input closed and interactive authentication disabled. The weekly cleanup uses ProcessStartInfo.CreateNoWindow. Keep the same protections on nested Git, PowerShell and Node calls. Avoid desktop input, browser sign-in, and editor launches in unattended jobs.

Run automated game clients through `Invoke-MinecraftCheck.ps1 -Kind ScriptedClient`. They require hidden input protection and silent audio. From the installed workspace run `./Test-BackgroundClients.ps1` to exercise launcher checks without opening a game. Use `python -B tools/workbench.py archive` for a read-only archive preview. Manual game launches and explicitly requested desktop checks stay separate.

## Automatic checkout archiving

From the installed workspace, run `./Enable-WorkbenchArchive.ps1` once. The limited Windows task **Minecraft Workbench Checkout Archive** runs at setup and every 15 minutes while signed in. It uses the signed-in GitHub CLI to check publication and pull requests. No resident service or Git hook is needed. Run `./Enable-WorkbenchArchive.ps1 -Disable` to remove the task.

`python -B tools/workbench.py archive` previews the candidates, time remaining and reasons for skipping a checkout. The scheduled command adds `--apply`. It observes the same eligible revision for at least an hour before moving it, rechecks the checkout under the build lock and keeps a receipt in `.workbench/archived-checkouts.jsonl`. The latest scan is in `.workbench/auto-archive.json`. Place `.workbench-keep` at a checkout root to keep it active or `.workbench/pause-auto-archive` in the workspace to pause all moves. Remove the marker to resume.

- Scope covers the registry, Riverside and the standard linked checkouts under each project's worktree folder or `CODEX_HOME/worktrees/<name>/<project>`. Git must show actual feature work or a matching completion receipt. Base, version and playtest branches, unrelated paths and detached snapshots without evidence of work stay registered.
- The revision must have landed locally and on the published base. Wands also checks upstream reviews and accepts the published playtest branch. A squash or rebase requires the merged PR for that exact head and its landed commit on main. Toolkit pins require direct ancestry.
- Local edits, pending checks, unfinished tracked tasks, open PRs, uncertain GitHub results, locks and conflicting destinations defer the move. An empty active record from `Feature.ps1 Start` closes on successful archival. For an explicitly tracked feature, complete the handoff and mark it done as usual.
- The task moves the entire folder to the project's archive and unregisters that linked checkout. It keeps local and remote refs. Existing `Feature.ps1 Retire` remains the immediate path for verified branch cleanup. To resume work after an automatic move, use `git worktree add <original-path> <branch>` from the main checkout and copy any needed ignored files back from the archive. For a detached revision use `git worktree add --detach <original-path> <tip>`.

## Disk retention

Open **Disk** to see the latest cleanup, large folders to review and clean feature branches already merged locally. Expand a cleanup row for the byte counts and any errors. From the installed workspace run

```powershell
python -B tools/workbench.py disk
python -B tools/workbench.py disk --review
python -B tools/workbench.py disk --apply
```

The first command previews eligible files. The second records a size and age inventory without deleting anything. The last command checks the directories again, removes eligible files and refreshes Workbench. `minecraft_disk` reads the latest cleanup receipt without starting a scan.

On Windows, run builds through `Invoke-MinecraftCheck.ps1`. For linked Git worktrees, Workbench disables Gradle file watching during the check so an idle daemon cannot block the archive move. Shared daemons stay reusable. If a private Gradle cache must live inside the checkout, set `GRADLE_USER_HOME` **before** calling the launcher. Workbench then uses a single-use daemon. If choosing the cache inside `-Run` or via `-g`, pass `--no-daemon` yourself.

For an existing watch, run an offline Gradle `help --no-watch-fs` with the same JDK, Gradle version and project options through the launcher. Verify the original daemon served the request. For a private cache, check `gradle -g <private-home> --status` and use `--stop` with that same private home only if its daemons are idle. Retry `Feature.ps1 Retire` once the handles are released. Leave shared daemons and active builds running.

On Windows, the first checkout retired through `Feature.ps1` at least seven days after the last cleanup starts a hidden `disk --due` sweep and review. Idle weeks do no work. A file lock prevents overlapping sweeps. The dashboard and regular refreshes never trigger deletions. Create `.workbench/pause-disk-cleanup` to pause automatic runs and remove it to resume.

| Material | Retention |
| --- | --- |
| Retired Gradle and Loom cache jars, Loom jar backups, local cache entries, compiled classes, compilation state and development jars | Remove after 24 hours |
| Retired standalone mod builds matching the normal versioned filename in `build/libs` | Remove after 14 days |
| Registered worktrees | Use automatic archiving or retire with `Feature.ps1` after a verified merge and completed handoff. Review large checkouts after 14 quiet days. Never retire based on age alone |
| Third-party test packs, including staged clients and servers | Keep all versions indefinitely, wherever stored. See [test pack retention](#third-party-test-packs) |
| Workspace scratch and claim test folders | Review after seven quiet days. Preserve worlds, settings and evidence until individually assessed |
| Source, saves, profiles, logs, screenshots, test reports, Workbench artifacts and user-wide dependency caches | Outside automatic cleanup |

Only direct children of a known project's `archive` with a retired pointer for that project's current primary checkout enter cleanup. Both the archive and each generated file must meet the age threshold. Put an empty `.workbench-keep` in an archive before a sweep to preserve it. Workbench skips registered checkouts, unknown layouts and links. It never follows a pointer to a Git directory or deletes an entire checkout. The files it removes are disposable. Rebuilding may require downloading dependencies again.

Review covers local project `worktrees` plus direct children of `workspace/.tmp` and `workspace/claim-gameplay` of at least 512 MiB. The newest file or directory write sets the quiet period. Check the branch, local changes, active jobs and any saves before retiring or archiving anything. The report is advisory. An old timestamp alone does not establish that a file is safe to remove.

The last results live in `.workbench/disk-cleanup.json` and `.workbench/disk-review.json`. Byte counts are logical file sizes. Shared storage, sparse files and other disk activity can change the observed free-space gain. Resolve a reported error and rerun `disk` to preview any remaining candidates.

## Install and inspect

Use the [workspace installer](../../README.md) first. Run these commands in the **installed workspace** in PowerShell 7 with Python 3.11 or newer.

```powershell
./Enable-Workbench.ps1 -RegisterCodex
python -B tools/workbench.py refresh
python -B tools/workbench.py plan builders-workshop --scope Iterate
python -B tools/workbench.py plan frenchies --scope Full
```

The Projects list includes Brine, Riverside and Workbench. The Current view discovers their checked-out feature branches at refresh. Use the project keys `brine`, `riverside` and `minecraft-workspace` with `track` to keep goals, tasks and history even after retirement. Riverside is tracked as a modpack with no standalone build matrix. Run `python -B tools/workbench.py refresh` after manual Git changes. Tracking a goal publishes a fresh snapshot automatically.

Open `.workbench/index.html` locally. **Live** means the page can see the local update marker. The visible tab checks `.workbench/version.css` every four seconds and checks again when you return. A newer snapshot reloads automatically, keeping the view, filters, scroll position and open details where possible. Changed features briefly light up. **Retrying** keeps the last page visible while the marker is unavailable. Keep both files together. No server is required.

Drop `-RegisterCodex` to initialize only the local data and dashboard. The project registration creates the parent Minecraft folder's `.codex/config.toml` only if absent. Existing settings are preserved. If the file already contains other settings, the script prints the section for review. In a new trusted Minecraft session, check `codex mcp get minecraft_workbench` from the project root. Remove just the named section to disconnect.

### Verify restored evidence

After restoring the Workbench database, integrations and artifact cache, run the read-only audit from the installed workspace before deciding which checks need a replay.

```powershell
python -B tools/workbench.py recovery-audit
python -B tools/workbench.py recovery-audit --mod builders-workshop --since 2026-12-28T03:00:00-05:00 --until 2026-12-28T22:00:00-05:00
```

The optional window uses completion times with an inclusive start and exclusive end. The mod filter includes companion checks involving that mod. The command verifies SHA-256 for each passing integration receipt and its recorded phase logs. It also checks every target of each passing queued parity build against its full SHA-512. JAR counts are per target reference. Raw launcher output without a recorded digest is outside the audit.

Inspect `verifiedIntegrations` and `verifiedJobs` alongside `issues`. A matching receipt can still have missing or changed logs. Restore missing files from a trusted copy and investigate differences before retrying the audit. Older combined receipts without phase hashes appear as `unhashedPhaseLogs` and cannot establish log integrity. The command returns nonzero if no qualifying records match or any evidence is unverified. It never launches tests, issues receipts, changes files or approves an old revision for release.

### Local world library

Run `python -B tools/workbench.py library` from the installed Windows workspace. The command opens the library, reusing an existing listener on 127.0.0.1 port 8764. Keep the process running while using the library. Use `--scan` to print the local inventory without a server, and optionally `--index-dev` for development worlds. Keep this output private.

- **Play** lists personal worlds and profiles. Search by name, folder, game version, or loader. The arrow shows the saved game version followed by the installed profile version. A matching version alone does not establish mod compatibility. Open the launcher to choose the profile, install packs and resolve dependencies.
- **Test** separates in-game profiles and isolated copies. Run worlds scans local development output on demand, including evidence. Compatibility shows reviewed pack memory requirements and copies a request for the guarded check workflow. It never launches a JVM.
- **Archive** lists backup folders and local world ZIPs from the configured launcher locations. Compare reads all files by SHA-256 except session locks. Different contents do not identify which world has the progress you want.
- **Open world** uses [Modrinth Quick Play](https://github.com/modrinth/code/blob/main/apps/app/src/api/shortcuts/mod.rs) for a matching installed Java release from 1.20 onward. Modrinth handles sign-in. Other launchers have manual handoff.
- **Open a copy in…** lists the original Modrinth profile and installed Test profiles that support Quick Play at the same or a newer game version. Close the source first. A verified copy gets its own folder and a Test label before launch. This copies the save alone. Check loader, mod and datapack requirements separately. The launcher can still ask for confirmation. A launch request does not prove that the map loaded. An existing world watcher can mirror new saves between paired profiles.
- **New vanilla profile** offers local Java release metadata from 1.20 up, excluding downgrades. Workbench creates a private [Modrinth pack](https://support.modrinth.com/en/articles/8802351-modrinth-modpack-format-mrpack) with the save under overrides, then opens the Modrinth import dialog. Confirm the import and use Quick Play there. The archive stays in its original location until recycled. This option omits mods and is intended for vanilla saves.
- **Back up** and **Save test copy** store verified copies without launching a game under C:\Minecraft\Workbench Library. Each copy has a source receipt. Close the world first.
- **Delete world…** and **Delete ZIP…** require a review of the selected path. The confirmation expires after two minutes and is bound to the selected item and its file metadata. Windows receives a Recycle Bin request. There is no permanent-delete command. Profiles, development results, nested worlds and multi-world archives are excluded.

This installation looks under `C:\Minecraft` for Modrinth and CurseForge and in the current Windows account for Java, Bedrock and Modrinth metadata. Labels live in `.workbench/library.json` and do not move files. Optional `.workbench/library-settings.json` accepts a `guides` object mapping Modrinth keys such as `modrinth/Riverside-0.1.1` or CurseForge project IDs to HTTPS guide URLs and a `downloads` array of standalone world directories relative to the Downloads directory beside the Minecraft library (here `C:\Downloads`). A guide opens separately without sending any save data. No library state is included in the private Site feed.

### Optional private Site sync

The existing Windows watcher also handles [automatic UI delivery](dashboard.md). Keep deployment status and snapshot freshness separate.

An owner-only Workbench Site can display a read-only copy on other devices. The local publisher includes feature goals, notes, tasks, Codex thread IDs, branch revisions and summarized release gates. Keep notes appropriate for the hosted audience. Raw reports, checkout paths, local commands and test logs stay on this PC. Never make this Site public.

With the private Workbench Worker deployed, configure its exact HTTPS origin once using `python -B tools/workbench_site.py --configure <origin>`. Enter the Sites service credential at the hidden prompt. Windows Credential Manager keeps it under the current user. Run `./Enable-WorkbenchSiteSync.ps1` in the installed workspace. The limited user task watches the local marker every five seconds while logged in. Only changes and startup trigger an upload and readback. Network failures retry with backoff. Check `.workbench/site-sync.json` for the last attempt. The visible Site checks for changes every 30 seconds. When the PC is offline it shows the last successful copy.

Stop the task with `./Enable-WorkbenchSiteSync.ps1 -Disable`. To disconnect permanently remove “Minecraft Workbench private Site” from Windows Credential Manager. Disabling uploads leaves the last hosted copy intact.

### Scheduling checks

The installed [check launcher](../Invoke-MinecraftCheck.ps1) reserves memory only for [reviewed modpack runs](#modpack-memory). Ordinary builds, headless checks and clients can start at any available RAM or Windows commit level when no pack holds a reservation. The same policy applies to isolated runs. Checkout and interactive desktop locks still apply.

When a Java windowed process is present, a pack has a reservation, or available RAM or Windows commit drops below 8 GiB, Workbench spaces expensive JVM starts four seconds apart. This gives Windows time to reflect demand without a fixed worker limit. Ordinary isolated headless operations remain independent. The launcher records this delay as `startupWaitMs` separately from resource and memory waits.

Each check writes local launch and outcome records in `.workbench/memory/<id>.jsonl`. The matching `.csv` records UTC time, available and total RAM, free Windows commit and commit limit in bytes every two seconds during execution and once at exit. The launcher writes each sample immediately so an interrupted run can leave useful evidence. Logging failures do not add launch restrictions. Samples cover the whole PC, including unrelated work, and can miss short spikes.

From the installed workspace, run `python -B tools/workbench.py memory-stats --days 7` to compare the lowest available RAM and commit, wait times and launcher outcomes by policy, kind, pack and reservation. Add `--runs` for checkouts, timestamps and trace IDs. The report includes runs last observed in the window and counts overlap from admission to the last observation, excluding queue time. Open traces may still be running or may have been interrupted. Earlier traces can supply minima without a sample file or pack name. Keep the files local.

When investigating a failure, check the referenced trace and compare nearby timestamps across overlapping runs. Treat `memoryWaitMs` separately from checkout or desktop waits in `resourceWaitMs`. A `returned` event only confirms control returned to the launcher. Verify the test receipt separately and check Windows and JVM logs before attributing an error to memory pressure.

For a modpack launch, both available RAM and free Windows commit must cover the reviewed reservation. While the pack runs, other checks respect that reservation without any extra margin. Workbench holds the full reservation until exit, even after the JVM allocates memory. Waiting jobs release checkout and desktop locks between attempts. A memory wait expires after 30 minutes by default. Use `-MemoryWaitSeconds` to change the timeout.

Run from the installed workspace in PowerShell 7 with Python 3.11+, Git and JDK 25. Use the appropriate branch from `git worktree list`. The default is main and Iterate (1.21.1 NeoForge). This example queues two independent builds. The Block & Brush world and Frenchies jar check start as soon as their respective builds pass. The world requires a matching closed standalone Field Day archive.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$workshop = python -B tools/workbench.py queue add builders-workshop
$dogs = python -B tools/workbench.py queue add frenchies
python -B tools/workbench.py queue prepare $workshop
python -B tools/workbench.py queue verify $dogs
python -B tools/workbench.py queue list
try { python -B tools/workbench.py queue run }
finally { python -B tools/workbench.py refresh }
```

Open the **Queue** tab. The latest snapshot lists active waits and the 30 most recent completed waits from the past day above the queue. Each record identifies the resource, delay, requesting check and, when known, the job and checkout that held it. A previous wait ending does not imply the check passed. Expand a row to see the full ID, input revision, output directory and log path. Queue time starts at submission, including time before dispatch. Lock wait measures acquisition inside the guarded launcher. Run time covers the worker's execution after validation. The dashboard is a snapshot. Use `queue list` or `minecraft_history` with kind `queue` for live status.

- **Build.** Use `queue add hammer --branch feature/example --scope Iterate --offline` for a registered local feature with cached dependencies. Use `--scope Full` only for the agreed wider pass. The scheduler pins branch, checkout, HEAD and a digest of local edits. It rechecks them under the checkout lock and again before caching outputs. If the inputs changed, enqueue a new build. Dirty results remain local iteration.
- **Reuse.** Pass a build ID to `verify` or `prepare`, even after the original checkout is retired. Add `--target 26.4.1-neoforge` for another target included in that build. Workbench stages a private jar, checks its full SHA-512, mod identity and ZIP integrity, and for `prepare` copies the matching standalone [Field Day](test-worlds.md) archive. Baseline bytes are pinned at submission. Each job owns its own `.workbench/runs/<id>/game` directory. A prepared save has no gameplay verdict. Runtime providers still need verification.
- **Dispatch.** `queue run` drains the local queue including new arrivals, exits when idle and returns nonzero for failed, blocked or interrupted attempts observed in that pass. Dispatchers take turns admitting independent work in submission order and release the scheduler lock before launching workers. Each launch retains its own lease through startup. An identical active main build can satisfy a scoped watch request. Merge requests wait up to two minutes for the previous landing and then recheck the current revisions and evidence. Waiting builds reserve their Git worktree against other scheduled writers. Existing direct runs still use the same [checkout locks](../Invoke-MinecraftCheck.ps1). Only private artifact consumers use isolated mode. No queued action launches a game, acquires desktop input, installs a profile or publishes. Keep client and GameTest launches in their existing protected runners.
- **Busy history writes.** Queue transitions and parity receipts retry a busy SQLite commit up to three more times with a two-second timeout each. The worker log records contention. The transaction keeps its original receipt ID and never repeats the build or file copy. Integration receipts keep their separate input revalidation policy.
- **Recover.** `queue cancel <id>` cancels queued work only. After an interruption, `queue recover` checks active attempts without dispatching. It also closes unfinished parity records from failed, interrupted or superseded jobs as interrupted once both launcher and worker leases are free. Existing outcomes are immutable. Live workers hold an exclusive file through completion, even when the dispatcher exits. A missing worker becomes INTERRUPTED. A changed checkout becomes SUPERSEDED when its pinned inputs no longer match before dispatch, when the worker acquires the lock or when it captures artifacts. Submit the new revision to check it. An interrupted or superseded run never satisfies coverage. The next `run` also performs this check. Inspect the log and ensure no orphaned build is still writing before retrying. `queue retry <id>` queues a fresh attempt with the same inputs for a failed or interrupted job. To retry a blocked consumer use `queue retry <child-id> --source <new-build-id>` with the same pinned build inputs. A retry never overwrites earlier evidence.

The queue database, logs, artifact cache and generated worlds are local. Preserve the database and referenced artifacts together. There is no automatic pruning. Never modify cache files. The CLI accepts a fixed set of operations, with no arbitrary command execution through MCP. See [the scheduling decision](decisions/007-workbench-scheduler.md).

### Java selection

Workbench runs standalone Gradle builds on JDK 25. Game JVMs follow [the Field Day target table](../worlds/field-day.json) for both loaders. Minecraft 1.21.1 uses Java 21. Minecraft 26.1.2, 26.3 and 26.4.1 use Java 25. Keep each mod's Gradle toolchain in sync with this table. A missing JDK or an unreviewed Minecraft version stops the check before it acquires the checkout. Set `JAVA_21_HOME` or `JAVA_25_HOME` to point to additional JDK installations.

```powershell
python -B tools/workbench.py java 1.21.1-fabric 26.3-neoforge
python -B tools/workbench.py java --direct 1.21.1
```

Use `-GradleTarget 1.21.1-fabric` when launching the wrapper for a specific target. For a direct game JVM, use `-MinecraftVersion 1.21.1`. With `-Modpack` the launcher derives the version from the reviewed manifest for the server, client or pair. Use the inherited environment and run `java` by name. The Java agent checks the running JVM before game startup even with an absolute Java path. The launcher records the Java selection alongside memory measurements and restores the caller's environment on exit.

### Standalone test server storage

The local runtime library keeps two independent copies of repeated server and library JARs on this drive. Closed servers retain each path through a read-only hard link. The backup is separate from all linked paths. Neither copy protects against drive failure. New tests still start with private writable files. The weekly cleanup never extends this library.

Use `python -B tools/workbench.py runtime-library verify` from the installed workspace to verify the stored inventory, both SHA-256 hashes per group and every server path. Before modifying or reusing a shared server in place, run `python -B tools/workbench.py runtime-library restore --folder <server-folder>` with the exact workspace-relative server directory and forward slashes. This copies the JARs back from the independent recovery files and marks that server private. Never clear read-only flags on shared links. For normal testing make a disposable copy using `shutil.copyfile` for private writable files.

Only compact closed standalone servers from a reviewed local inventory with no jobs using those directories. Use `runtime-library preview --inventory-path <audit.jsonl.gz> --sha256 <reviewed-digest>` and check the path list and expected savings before running `apply` with the same arguments. The first application pins the compressed inventory in `.workbench/runtime-library`. A retry uses the identical inventory and skips completed links. Keep the inventory and library together. Verification reports changed inputs. Investigate those before retrying. Eligible bytes describe the original audit and do not accumulate across runs.

Only groups of three or more independent matching files in the reviewed standalone test roots qualify. The inventory records workspace paths, file IDs, sizes, timestamps, allocations, link counts and SHA-256 values. Include a `streams` mapping of Windows stream names to SHA-256 digests where present. Loom cache metadata (`:ETag:$DATA` and `:LoomHash:$DATA`) must match within a group and survives recovery. Unknown streams block replacement. Exclude all pack installations, scratch and staging folders, mod JARs, saves, configuration, evidence reports, installed profiles and development checkouts.

### Third-party test packs

Keep each version as a local regression baseline. Preserve the original exports, complete client and server installations, local dependencies, scripts, settings, worlds and matching memory profiles. An export alone can require downloading mods again. Keep baselines outside generated output directories. If storing a copy in a retired archive, pin the archive with `.workbench-keep`. Disk cleanup also skips trees with pack manifests, ZIP or MRPACK archives, or common runtime markers such as `mods` and `server.properties`. A size listing is informational.

- **Explicit requests only**. Never run third-party modpack tests by default, on a schedule or solely for release preparation. Supply `-ThirdPartyPackRequested` only when Jeremy explicitly requested the test. Use a disposable copy of the requested local version with downloads and updates disabled. If it cannot run from local files, report the missing inputs and skip that pack. Never substitute a different version.
- **Release preparation** is the only time to check for newer official stable releases. Compare published metadata with the local versions and report differences. Do not fetch pack files, launch an installer or change the library. A newer version does not invalidate a result for an older one.
- **Explicit additions** go in a separate version directory only when Jeremy requests one. Append the reviewed manifest and heap settings for the new version. Keep every older entry and installation. Never prune packs based on age, disk use or a replacement release.

This policy covers third-party compatibility packs. The workspace's own playtest profile exports follow their [profile workflow](../skills/minecraft-playtest-profile/SKILL.md).

### Modpack memory

Use the [private 26.1.2 profile probe](profile-probe.md) for fresh and reopened
Fabric and NeoForge checks of the pinned local exports. It never updates a pack.

A live memory lease carries a diagnostic owner file. In local
`python -B tools/workbench.py memory-stats --runs` output, follow the
reservation ID and origin trace to the launcher in another lab. The launcher
checks PID creation time before attributing an overlap. An unreadable or stale
owner leaves a held reservation anonymous. Only the exclusive lease counts
toward admission, once. A file left by a crashed process reserves nothing.


Before deciding whether to support a pack, check its official client manifest, author guidance and matching server distribution. Record the release, loader, canonical manifest SHA-256, recommended MiB (null if absent), sources, review date, rationale and chosen heaps in [modpack-memory.json](../modpack-memory.json). Distinguish local estimates from author recommendations. Check the server launch arguments separately. An entry permits a memory plan only. Verify compatibility and gameplay independently, including the existing stock Better MC BMC3 blocker for Frenchies.

From the installed workspace, use the original official client export or its unmodified manifest even for a server test. Review any changed manifest before running. The planner prints its fingerprint on a miss. Keep the prepared test copy separate.

```powershell
python -B tools/workbench.py pack-memory $clientZip pair
./Invoke-MinecraftCheck.ps1 -Checkout $privateRun -IsolatedRun -Kind ScriptedClient -Modpack $clientZip -PackMode pair -Run {
    python -B ./join.py
}
```

- Use `server` with Headless, `client` with ScriptedClient for a local save, or `pair` with ScriptedClient for a dedicated join. The latter reserves both JVMs up front. One pack scenario runs at a time. Use isolated mode only with private outputs and prebuilt inputs. Never start multiple scenarios in a single reservation.
- Use HotSpot. A single-role launch receives the planned heap through process-local `_JAVA_OPTIONS`. For a pair, import `pack_java` from [workbench_packs.py](../tools/workbench_packs.py) on the installed tools path. Replace the two fixture calls to `subprocess.Popen` with `pack_java("server", server_args, ...)` and `pack_java("client", client_args, ...)`. Pass Java directly with the inherited environment. Each child receives its own heap limit after argument files. Do not nest another launcher or start an unguarded client.
- Keep the printed plan with the test log. Verify each live JVM's `MaxHeapSize` with `jcmd <pid> VM.flags` or an equivalent runtime observation. Record peak use, load, join, restart and any exclusions. Exit through normal in-game shutdown and server `stop`, then wait for owned processes. A forced exit can trigger Crash Assistant even after a successful join.
- [ATM guidance](https://allthemods.github.io/alltheguides/) suggests 8–12 GiB for most clients. Check the [server guidance](https://allthemods.github.io/alltheguides/help/server/) and release files too. ATM11 1.0.0 uses 10 GiB client and 8 GiB server for these tests. The local 4 GiB allowance per JVM for native allocations makes 26 GiB for a pair. The pair requires 26 GiB of available RAM and 26 GiB of free Windows commit at launch. Revisit estimates against measured use before expanding coverage.

## Integration checks

For changes to the Frenchies delivery or FloraFauna Husk multiplayer scripts, `integration-change` includes `selectionComparison`. It shows which provider checks would drop if the script ran only its own protected multiplayer path. Unknown inputs and provider pin changes retain their checks. The live plan and merge requirements stay intact. A run stores `selection-comparison` with both revisions, actual outcomes and any failures the narrower plan would miss. Before narrowing coverage, check these records, run `./Test-BackgroundClients.ps1` on Windows and verify the protected multiplayer scenario itself. The preflight only checks launch guards.

Run `python -B tools/workbench.py storage-compare <before-sha> <after-sha>` with full Block & Brush commit IDs. Only a change confined to PalettePlaytest.java or to the NeoForge MalletTests.java fixture qualifies for detailed comparison. Each target needs matching SHA-512 parity archives, validated storage receipts, compiled classes and resources, test sets, provider pins and observed versions, launcher and JDK fingerprints. Workbench compares Git blob IDs for the harness, provider and loader configuration and Gradle inputs at each revision. Missing proof or a newer unfinished attempt prevents a candidate. These hashes cover declared dependencies and recorded builds. The receipts cannot establish the bytes of every external runtime JAR. Keep the changed gameplay checks, all required parity and the integration preflight.

Build and install the standalone mod even when an integration is unavailable. Workbench skips that integration and shows which features must stay hidden. Adding a compatible official provider on a later launch enables the features automatically. Provider checks start without the extra mods and repeat with them. Workbench rejects a changed build between these launches. A selection containing only unavailable integrations exits cleanly and records no pass.

Update `providerTargets` when official loader or game support changes, alongside the owning repository's pins. A missing expected pin, an unofficial distribution or an unexpected runtime pin blocks the check. The package checks reject hard dependencies on a companion, unsupported slot data and unguarded integration recipes.

Use the **Integrations** view or read-only `minecraft_integrations` tool for current main revisions. From the installed workspace run

```powershell
python -B tools/workbench.py integrations
python -B tools/workbench.py integrations --run
python -B tools/workbench.py integrations --suite workshop-storage --target 26.1.2-fabric --run --retry
python -B tools/workbench.py integrations --mod hammer --run
python -B tools/workbench.py refresh
```

The preview starts nothing. Full submissions and merge preflights list the revision and suites with targets that need a launch. A vanished integration owner or a keyboard interruption leaves INTERRUPTED evidence. A changed revision leaves SUPERSEDED evidence and blocks the dependent targets. Actual test failures retain FAIL. Use `--branch` for the same registered branch of all participants in the selection. The default uses clean main checkouts. Select `--offline` for cached Gradle inputs. Failed or interrupted attempts need `--retry`. Use `--fresh` to repeat a current pass. The CLI exits unsuccessfully when requested work fails or is blocked.

| Suite | Cases |
| --- | --- |
| workshop-storage | Network linking, real material payment, Curios slots, recovery and standalone inventory |
| frenchies-providers | Official runtime combinations from Frenchies, including absence controls |
| mining-light | Native client terrain lighting with no external lighting provider |
| mining-light-sodium | The same lighting checks using the official Sodium renderer |
| companions | Matching four-mod world, overlay callback, ownership after reload and held-tool wheel switching |

The [registry](../ecosystem.json) and each owner's `gradle/providers.json` determine the server combinations. Workbench checks runtime coordinates against the official projects in `officialProviders` before starting Gradle. Verify the publisher and loader support before adding a project. Pin only official releases for that Minecraft version and loader. Leave unsupported cells empty. API-only entries never count as runtime coverage. Review new releases when refreshing pins. The CLI only runs the fixed repository adapters.

When the Gradle wrapper reports access denied on its exact distribution ZIP lock, the first attempt remains FAIL with its log. Workbench marks later launches needing that same lock BLOCKED for this batch and names the original attempt. Independent caches and distributions can continue. After resolving access, use the normal retry or repeat the feature preflight. All affected targets still need current evidence. Never remove a live cache lock.

### Change-driven integration checks

Integration runs reserve each participating repository and branch together, including paired changes. The same branch name in unrelated repositories can run independently. Plans fingerprint the shared runner and the scripts used by that suite, ignoring line-ending differences. Changes confined to combined private checkouts leave provider evidence reusable. The storage runner checks individual inputs again before recording a result and names changed components without printing runtime options.

Full feature submissions and `Build-PlaytestMod.ps1 -MergeFrom` automatically run the affected checks. [Early playtests](verified-delivery.md#early-feature-playtest) can use the fast dependency before Full finishes. The separate [nightly workflow](regression-watch.md#incremental-nightly-coverage) covers the broader matrix. The 3 AM retrospective reads existing evidence only. Dashboard refreshes and dependency discovery do not start gameplay checks.

```powershell
python -B tools/workbench.py integration-change frenchies --branch feature/example
./Invoke-WorkbenchIntegrations.ps1 -Mod frenchies -Branch feature/example
```

The first command previews the diff against local main. The second runs that selection, retrying incomplete checks and reusing matching passes. Start with a clean, committed feature containing the latest main. Changes confined to documentation or the patch number skip integrations. Standalone parity, provider and lighting checks keep their own selection rules.

For a feature, the [registry](../ecosystem.json) maps shared controls and integration files to the relevant scenario. Workbench prefers 1.21.1 NeoForge for common inputs and chooses a matching runtime for loader or version adapters. Add a matching rule when introducing a new cross-mod boundary.

* A wheel input change tests Hammer and Block & Brush alone. The runner uses a verified two-mod [Field Day baseline](test-worlds.md) named `Base-<target>-<loader>-block_and_brush+hammer.zip`. Prepare that baseline if it is missing.
* A change to the registered reload or compatibility paths checks the four mods together through save and rejoin. Explicitly paired features exercise both scenarios.
* Unrelated changes skip companion checks. Run `python -B tools/workbench.py integrations --suite companions --run` for an explicit matrix or release preparation. A focused result cannot certify the full suite.

Independent combined jobs create short-lived detached worktrees pinned to the chosen feature and clean companion commits. These can overlap other branches and server suites. Jobs sharing writable Gradle roots stay ordered, as do world preparation and save/rejoin. Workbench verifies the original inputs again and archives the logs before removing its clean temporary worktrees. Failed phase logs are retained under the attempt's `failure` directory. Never bypass the checkout guard to gain concurrency.

For a coordinated namespace change that cannot run with the current companion main, set `MINECRAFT_PAIRED_FEATURES` in the launch process to a comma-separated list of companion keys. Each listed participant must have a clean worktree on the same feature branch containing its latest main. Use the same selection for preflight and merge. The report pins every participating revision. As each companion lands, remove it from the list and recheck against main. The old main of the mod being merged supplies only the comparison revision. All built checkouts must declare their registered mod ID.

For ordinary shared Java and Kotlin edits, the registry’s `featureTerms` and changed lines identify storage, Frenchies providers and mining light interactions. Exercise representative supported runtimes per loader. Retain affected adapters, sensitive changes, runtime pin changes and existing failures. Register new provider boundaries alongside the code. Explicit requests and official releases keep the full applicable matrix.

Changing an official runtime pin in `gradle/providers.json` selects its suite and affected loader and version pairs. For example a Fabric Sodium pin affects the corresponding Sodium lighting check. A candidate listed by `dependencies --refresh` becomes a test input when adopted in the owning repository. Provider server suites use a whole supported combination and its standalone control. No compatible official provider means no provider launch.

Failures, missing evidence and changed participants block the Workbench handoff. The local merge helper verifies the selection and evidence again before moving main. This protects the workspace merge path. A raw Git command or a GitHub merge outside Workbench does not invoke the helper. Use the full matrix command above only for a deliberate audit. Results and logs live under `.workbench/integrations`. See [the decision](decisions/009-integration-checks.md).

For a successful combined check, open `archived.json` in the run directory. Its preparation and phase logs live in the adjacent `logs` folder. Workbench verifies their hashes on reuse, even after the feature checkout retires. Keep that folder with the receipt. The original `result.json` retains the runner's original paths.

### Failure triage

Use the **Triage** tab for failure history, including earlier attempts that later passed. Filter by mod, case, revision or reviewed diagnosis. Queue hints recognize common failures in the last 128 KiB of the local worker log. Only the predefined hint appears in triage. Missing logs and unmatched diagnostics stay unknown. Archived XML alone establishes neither the running revision nor the cause.

```powershell
python -B tools/workbench.py refresh
python -B tools/workbench.py triage --mod hammer
python -B tools/workbench.py regress hammer --branch feature/example
python -B tools/workbench.py regress frenchies --scope Full
```

The read-only `minecraft_failure_triage` role follows [the diagnosis skill](../skills/minecraft-failure-triage/SKILL.md). Inspect the precondition and first failing assertion. Keep the same fixture when comparing implementations. Hold gameplay fixed to check a suspected fixture problem. If more than one explanation remains plausible, leave it unknown. The coordinator requests a targeted replay from the playtester and preserves both reports under `evidence/<mod>/` with their commands, actual loaded versions and local changes.

After refresh, copy the report IDs (relative path plus digest) or unique SHA-256 digests from Reports. The coordinator can record a reviewed comparison locally. For example, set `$failed` and `$passed` to the two replay IDs for Hammer's dimension-transfer case.

```powershell
python -B tools/workbench.py compare $failed $passed --case hammer:hammer_mining_cross_dimension `
  --revision 23622132edd771df4e7d588b8b0c13f24bd815f7 --control-revision 03908b9901d8609681841cb363230cfdca2e8eda `
  --target 26.3-fabric --change gameplay --assertion "The Nether stone must survive a delayed Overworld cut." `
  --evidence "Same test on both builds. Applied only HammerMiningGameTests and HammerMiningTransferTest from the fix to the parent."
python -B tools/workbench.py refresh
```

The command rechecks both indexed digests, mod, class, single executed case, failure then pass, declared target and local commit existence. The reviewer supplies the revision attribution, actual runtime, assertion and diagnosis (`gameplay`, `fixture`, `environment` or `unknown`). A comparison appends a local note to the original failure. It grants no coverage and never overwrites an earlier result. Keep secrets out of notes.

### Regression planning

For Block & Brush, `python -B tools/workbench.py survival 26.3-neoforge --case block_and_brush:survival_mallet_edit` checks a selector against the same inventory as CI without starting Gradle. Omit `--case` to list registered standalone Survival cases. Use `--branch` for a feature checkout. For execution use the installed headless launcher with `python -B scripts/survival.py 26.3-neoforge` from the checkout. Provider cases stay in the storage matrix.

The read-only `minecraft_regression_planner` role follows [the planning skill](../skills/minecraft-regression-planning/SKILL.md). `regress` accepts a registered standalone mod and local branch. A feature compares with its merge base against local main. Clean main compares with its first parent. When a patch commit names its parent in `Minecraft-Patch-For`, the comparison includes that parent's change too. Dirty main compares with HEAD. Pass `--base <full-commit-sha>` for a direct comparison against another local commit. Include uncommitted and untracked changes when interpreting the result.

Path rules suggest candidate fixtures, source files, assertions and gaps. Inspect unmapped changes, registry contracts and target-specific conditions before choosing checks. Iterate covers 1.21.1 NeoForge. Full lists declared targets. A class on disk does not prove that it runs on every target. Use isolated GameTests for controlled setup, standalone [worlds](test-worlds.md) for saved scenarios and the minimum needed stations for an integration. Neither the planner nor the triage reader runs tests.

### Sequence exploration

Use [permanent regression cases](regression-cases.md) to turn a reduced failure with a matching failing replay and passing control into a tracked test. **Maintenance** finds these triples and offers the exact promotion command. Review the destination checkout before running it. **Explore** and `minecraft_history` with kind `sequenceCases` show the resulting case receipts.

Workbench compiles the selected checkout's Java sources and a test harness in a private directory. It stores each action so replay does not depend on recreating a random stream. These checks exercise isolated rules. Use the owning mod's fixtures for in-world behavior, client gestures and multiplayer interactions.

| Command after `explore` | Rule under test | Limits |
| --- | --- | --- |
| `hammer` | Tap, double-tap, hold thresholds and reset on the pinned Hammer gesture recognizer | Client events and packets require a client test |
| `frenchies` | Pickup progress, abandonment and retry deadlines for two item identities | Navigation and delivery need the in-world runner |
| `florafauna` | Nested transaction snapshots, rollback and commit callbacks on two integer-backed slots | Uses only the 1.21.1 NeoForge transfer implementation. Live inventories require GameTests |
| `brush` | Block & Brush Paintbrush request cancellation, reselection and delayed replies | The historical control is available for this case only |

Use JDK 25 in the installed workspace and trusted checkouts. Use `--branch feature/example` to select a registered checkout. The default is local main. New harnesses live under [sequences](../tools/sequences) and use the Java fixture hash as their fixture revision. Block & Brush provides its own [BrushSequence](https://github.com/jeremyepling/block-and-brush/blob/main/src/test/java/net/j40climb/mallet/client/BrushSequence.java).

```powershell
python -B tools/workbench.py explore brush --seed 20261220 --steps 64 --runs 8
python -B tools/workbench.py explore hammer --seed 20261220 --steps 128 --runs 16
python -B tools/workbench.py explore frenchies --seed 20261220 --steps 128 --runs 16
python -B tools/workbench.py explore florafauna --seed 20261220 --steps 128 --runs 16
python -B tools/workbench.py refresh
```

Each seed generates legal Use, accept, deny, Escape, delayed acknowledgement and reset events from a separate model. Each candidate starts with a fresh request tracker. Workbench copies only the two request classes and the mod-owned test into a temporary directory for compilation. It executes Java from that checkout. No Minecraft client, server, save or profile is involved. Use the guarded Brush Brine runner to verify actual controls or rendering.

**Reproduce the historical failure.** The first two commands that exercise the old behavior below intentionally return exit code 1. Run them individually in PowerShell with native exit errors disabled for these expected failures. Copy the first output's `id` to `$id` or open **Explore** in the refreshed dashboard.

```powershell
$failure = python -B tools/workbench.py explore brush --historical --seed 20261220 --steps 64 | ConvertFrom-Json
$id = $failure.id
python -B tools/workbench.py explore replay $id
python -B tools/workbench.py explore replay $id --control
python -B tools/workbench.py refresh
```

The historical check needs Git object [799aae3](https://github.com/jeremyepling/block-and-brush/commit/799aae34662d103d0732408bda23219b6530cb96). It uses those original request classes and adapts just the temporary fixture's Escape call to `begin`, the entry point used before `close` existed. The recorded method identifies this difference. The short failure is `USE,ACCEPT,ESCAPE,USE`. The request tracker blocks the final Use while the previous cancellation is still in flight. The current implementation allows it. [BrushSequenceTest](https://github.com/jeremyepling/block-and-brush/blob/main/src/test/java/net/j40climb/mallet/client/BrushSequenceTest.java) includes the four actions, a late reply and retry controls.

- Choose 1–256 steps and 1–32 consecutive seeds per invocation. Stop at the first failure or unstable observation. Exit 0 means pass, 1 means failure or instability, and 2 means rejected input or execution error.
- Workbench checks the same named failure twice. It tries removing chunks, then individual actions. Invalid prerequisites and different failures never count. A successful reduction has no single removable action preserving the failure. A 2,048-candidate budget can leave a partial reduction. Two independent replays check the shortened result. Inconsistent results are marked UNSTABLE. Investigate them before promoting a case.
- Replay uses the reduced sequence by default. Add `--full` for the original. A source digest mismatch stops normal replay. A control deliberately allows changed production code and requires the same test source. Restore the original files for an exact replay of a retired or dirty checkout. Check the recorded JDK and input revisions. Every replay gets its own local row linked by `replayOf`.
- The read-only `minecraft_history` tool exposes `kind=explorations`. The dashboard keeps historical controls separate from current failures. Record a newly reproduced sequence as a named test in the owning suite, then verify the test on the failing and corrected implementations.

To add an adapter, keep the action vocabulary, legal transitions and preconditions explicit. Pass the generated list and a batch evaluator to `explore` in [workbench_explore.py](../tools/workbench_explore.py). Return one PASS, INVALID or stable `FAIL:assertion-name` per candidate. Fail the runner on infrastructure errors. Keep gameplay assertions and the pinned regression with the owning mod. For a world-based adapter use a private fresh world for every candidate and confirm its environment before accepting a result.

### Save and multiplayer checks

Use **Coverage** for an overview of each primary checkout. Its badge summarizes restart evidence for that revision. MIXED preserves a failure alongside later successes. STALE indicates that only another revision has evidence. Expand a row for targets, exact restart IDs and latest per-target build results. A changed or dirty primary checkout cannot inherit a pass. Feature-branch evidence stays in **Restarts** until the primary checkout reaches that same revision. The read-only `minecraft_status` tool returns this overview in `coverage`. Its target filter applies to ecosystem checks. Coverage always lists the full matrix.

#### Hammer, Block & Brush and FloraFauna

Use a clean Workbench parity job containing 26.3 Fabric. Persistence and benchmark commands also accept the direct Full receipt ID suggested by maintenance. Workbench rechecks the archived jars against the clean primary revision before using a direct ID. Run the following in the installed workspace with a JDK 25 on PATH and JAVA_HOME pointing to that JDK. The local Fabric template under `manual-playtests/frenchies-field-day/fabric` must be configured with an accepted EULA, one Fabric Loader, the matching server and Fabric API. The historical directory name is shared. Each run has its own mod, station, server files and world.

```powershell
$job = python -B tools/workbench.py queue add hammer --scope Iterate --offline
python -B tools/workbench.py queue list
# Inspect pending jobs first. This dispatches the entire pending queue.
python -B tools/workbench.py queue run
./Invoke-WorkbenchPersistence.ps1 -SourceId $job
python -B tools/workbench.py refresh
```

Use `builders-workshop` or `florafauna` in place of `hammer`. Reuse an existing passing queue ID to repeat a check on identical jar bytes. The runner verifies the jar digest and the loaded versions of the mod, Minecraft, Java, Fabric Loader and Fabric API. It uses [the shared builder](test-worlds.md) to cache a closed baseline specific to the runtime, jars, generator and recipe. A changed archive fails validation. Every attempt copies that baseline once. The first server checks the untouched station, seeds unique state through console commands, reads it back and saves. The second opens that same save, then reads the same state without reseeding. Private files and logs stay under `.workbench/restarts/<run-id>`. The first launch or readback error stops the case. Failed server phases appear in Triage.

| Mod | Observed after restart | Still needs gameplay coverage |
| --- | --- | --- |
| Hammer | Resonant Hammer with a unique name, 5×5 mining mode, favorite, charge 17 and count one | Wheel input, mining and thrown-tool recovery |
| Block & Brush | Paintbrush preset with a unique seed and the expected serialized paint settings | Applying the restored preset, structural history and multiplayer undo after restart |
| FloraFauna | Storage Anchor with its original UUID and a single manual link to the station barrel | Player linking, item routing and recovery after restart |

These are zero-player, same-build checks. They do not establish upgrade compatibility, a multiplayer result or a performance baseline. The three cases have no other game or loader coverage through this runner. Visual comparisons accept matched evidence from all four projects.

Use `./Invoke-WorkbenchPersistence.ps1 -SourceId $job -TwoPlayers` to exercise [two embedded players across a restart](two-player.md). Hammer and Block & Brush exchange tools, reopen in reverse order and change one restored tool. FloraFauna checks a Husk before owner login and verifies refusal and one successful recovery. Each case runs on its own 26.3 Fabric save. Frenchies uses its [separate endurance case](#frenchies).

#### Two-player GameTests

Run these from the installed workspace with a clean main checkout. Each wrapper acquires its own headless checkout lock, so independent mods can run concurrently. Use `-Offline` when dependencies are cached.

```powershell
./Invoke-WorkbenchMultiplayer.ps1 -Mod hammer
./Invoke-WorkbenchMultiplayer.ps1 -Mod builders-workshop
./Invoke-WorkbenchMultiplayer.ps1 -Mod florafauna
python -B tools/workbench.py refresh
```

| Mod and target | Expected observation |
| --- | --- |
| Hammer 26.3 Fabric | One player's tunnel cut leaves the other player's single-block mode intact |
| Block & Brush 26.3 NeoForge | A conflicting undo preserves inventory and history. The original edit can be undone once after the second player reverts the move |
| FloraFauna 26.3 Fabric | Replacing a chamber invalidates a second player's stale menu and drops the twelve named copper items exactly once |

These cases use two server-side players during one server session. Block & Brush reopens its journal in that session. Its Fabric test registry currently lacks this selector. Frenchies uses the two-player restart fixture below. **Coverage** reports live GameTests separately from two-player restarts.

**Multiplayer** shows each attempt and its local evidence directory. A pass requires a clean pinned revision, a successful Gradle run, fresh XML with exactly the requested test, and the loaded runtime and completion marker in the fresh log. An unmatched selector is a coverage gap. Review the log before diagnosing gameplay. The launcher uses the checkout's disposable GameTest directory. Raw logs stay local under `.workbench/multiplayer`.

#### Frenchies

From the installed workspace use JDK 25 and a clean Frenchies main checkout. The pilot requires the closed Frenchies Field Day `Base-1.21.1.zip` with the approved Create jar, backpacks and other pinned providers. Leave the archive unchanged. The mod version can advance on the private copy. Minecraft stays on 1.21.1 NeoForge.

```powershell
./Invoke-WorkbenchEndurance.ps1 -Ticks 1600 -Offline
python -B tools/workbench.py refresh
```

Omit `-Offline` if Gradle needs dependencies. The wrapper checks the original archive digest and clean revision, obtains the checkout lock, and runs [the Frenchies server fixture](https://github.com/jeremyepling/frenchies/blob/main/docs/testing.md#field-day-endurance). The first server saves cargo in flight. A second server opens that same private save. Two embedded Survival players have separate dog teams and delivery lanes. The mod verifies owner permissions, dog identities, equipment, cargo conservation and explicit resume behavior. Repeat runs always create new private copies.

Add `-ExerciseCatchUp` on Frenchies main to force a departure during reopening. Use `-Branch feature/example` to check a registered worktree containing the fixture. A passing control requires saved custody, a matching follower UUID returning within 200 ticks and a completed delivery run. Workbench keeps the control separate from ordinary endurance timings. A transient count of three live dogs alone cannot prove loss or recovery.

**Restarts** requires distinct team files, the saved batch count, matching runtime and provider versions, and the copied recipe. A PASS requires both passing server results and complete timing samples. When the second server reports a failed assertion confirmed in its log, the importer records FAIL, returns a nonzero exit code and surfaces it in Inbox and Triage. Earlier launch errors and incomplete evidence stop the runner without a receipt. Only passing restarts qualify for timing comparisons. Preserve the run directory under the checkout's `versions/1.21.1-neoforge/.tmp/cargo-multiplayer/` with its results. The local database retains summaries, hashes and timing series. To import an already verified run from the same checkout, use `python -B tools/workbench.py restart <run-id> --ticks 1600 --revision <recorded-sha> --archive-sha512 <pre-run-digest> --host <machine>`. Use the values recorded before launch. An import relies on the operator's attribution.

### Regression baselines

References are local decisions. Review the first input and approve its evidence ID. Each new matching capture or completed benchmark automatically produces a comparison. **Baselines** shows active references. **Regressions** keeps earlier comparisons, including those made against retired references. A REVIEW calls for inspection. It cannot fail a release or silently become the new baseline.

#### Visual checks

Use a guarded scripted client's PNG. Supply the same scene and setup on subsequent runs. Include camera, render settings, resolution, resource packs and pose. Use the clean commit recorded at capture time. Omit `--revision` for historical evidence of unknown origin. The supplied commit is an operator attribution. A check without it never closes a current revision gap.

```powershell
$capture = python -B tools/workbench.py capture hammer 26.3-fabric $relativePng --label open --scene mining --setup $setup --revision $commit | ConvertFrom-Json
python -B tools/workbench.py baseline approve $capture.id --note "Reviewed open wheel in Field Day" --tolerance 8 --max-pixels 0
./Save-PlaytestEvidence.ps1 -Mod hammer -Scenario wheel -Label repeat -Path $newPng -Target 26.3-fabric -Scene mining -Setup $setup -Revision $newCommit
```

The first path is relative to `evidence/hammer`. The helper archives the next PNG and reports the comparison while still returning the archived path. Without visual parameters it only archives. Optionally restrict approval with `--region X Y WIDTH HEIGHT`. A pixel counts if any channel exceeds tolerance. More than the budget triggers REVIEW. Different scenes, setups, loaders or mods need separate references. A size mismatch gives INCOMPATIBLE. A repeated import of the reference cannot earn a pass.

#### Repeat the 26.3 Fabric visual cases

Choose a fresh world for each client. Run the owning script under `Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` from the installed workspace. Check the hidden guard message, scenario success and exact clean revision. Use the same rendering configuration. Archive the same frame with a distinct run label. Use `baseline list` for the exact scene, setup string and region. The table lists the initial cases. Local references can change after review.

| Mod | Script in the main checkout | Frame to compare |
| --- | --- | --- |
| Hammer | `./scripts/test_hammer.ps1 -Scenario radial -Target 26.3 -Loader fabric` | Both Tempest Hammer wheels with V remapped at 960×540 |
| Frenchies | `./scripts/test_dev_world.ps1 -Scenario ownermenu -Target 26.3 -Loader fabric` | Pip sitting with the fawn coat, daytime owner menu at 1600×900 |
| FloraFauna | `./scripts/test_dev_world.ps1 -Scenario barrier -DevMods none -Target 26.3 -Loader fabric` | First-person view of the barrier at 1600×900. Keep the crosshair and target block centered. |
| Block & Brush | `./scripts/test_brush.ps1 -MaterialPreviewOnly -Target 26.3 -Loader Fabric` | Brush Brine 5×4 Mallet wall, slot 2, default shader and scale at 1280×720 |

Example for recording an independent repeat using the active local metadata

```powershell
$refs = python -B tools/workbench.py baseline list | ConvertFrom-Json
$ref = $refs | Where-Object { $_.mod -eq 'hammer' -and $_.target -eq '26.3-fabric' -and $_.group[3] -eq 'Hammer wheels' }
./Save-PlaytestEvidence.ps1 -Mod hammer -Scenario workbench-visual -Label $runLabel -Path $png -Target $ref.target -Scene $ref.group[3] -Setup $ref.group[4] -Revision $commit
```

Only reuse the setup string after confirming it matches the new run. A different camera or display configuration needs its own reference.

#### Server benchmarks

Use JDK 25 with `java` and `jstat` on PATH, permission to read the child JVM counters, and a clean passing queue job with a 26.3 Fabric jar. The local Fabric server template must be configured as for [save checks](#save-and-multiplayer-checks). Run one benchmark at a time on a quiet host. Use the first ID printed by the wrapper to review the samples under **Benchmarks**.

```powershell
./Invoke-WorkbenchBenchmark.ps1 -SourceId $job
python -B tools/workbench.py baseline approve $benchmarkId --note "Local Field Day measurement" --percent 25
./Invoke-WorkbenchBenchmark.ps1 -SourceId $candidateJob
python -B tools/workbench.py refresh
```

Each run uses a fresh, isolated station and zero players. The three tool and automation stations use their configured persistence state. Frenchies uses its Open Yard and checks the agility hurdle. The server warms up for two 500-tick sprints, then records ten more. Each sample includes mean milliseconds per tick from sprint throughput, used Java heap in MiB from `jstat -gc`, and wall time to acknowledge `save-all flush`. The last metric includes console scheduling and disk work. The comparison uses the median of each series. This workload excludes player actions, rendering and network latency.

The default advisory budget is an increase greater than both 25% and a noise floor of 0.05 ms per tick, 32 MiB used heap or 10 ms per flush. The host, JDK, workload, providers and recipe must match. Inspect raw samples and repeat alerts. Garbage collection timing can change heap readings even with identical jars and saves. A single comparison cannot diagnose a leak. For an active courier workload use the separate Frenchies timing comparison below.

Use `python -B tools/workbench.py baseline list` to inspect current policy and `baseline check <evidence-id>` to compare an existing input. Approving another reference for the same setup requires `--replace <baseline-id>`. Use `baseline retire <baseline-id> --note "Reason"` to stop checking one setup. Approval and retirement retain history.

### Visual and performance comparisons

To compare two restart IDs, run `python -B tools/workbench.py timing <first-id> <second-id>`. Match the machine, test duration, loader, baseline and providers. The mod build may differ. Compare the save and reopen phases separately. The measurement is the mean server tick duration in each 100-tick window. Workbench drops the first two windows and the variable tail after the requested duration, then reports median, nearest-rank p95 and maximum of those means. Inspect multiple runs before drawing conclusions. These measurements have no release threshold.

Use protected framebuffer captures from the same scene, camera, resource pack, graphics settings and window size. Save each PNG under `evidence/<mod>/`. The operator supplies the setup and source labels. Include revision identifiers where known. A historical image with unknown provenance can illustrate a change but cannot certify a revision.

```powershell
$setup = 'Tool comparison 17, main hand, hotbar visible, fixed wall view'
$a = python -B tools/workbench.py capture builders-workshop 26.1.2-neoforge handheld/neoforge-17-held-paintbrush-hotbar-34eb42f84b6baaab.png --scene 'Held Paintbrush' --setup $setup --label 'Original handheld brush' | ConvertFrom-Json
$b = python -B tools/workbench.py capture builders-workshop 26.1.2-neoforge honey-tools/neoforge-17-held-paintbrush-hotbar-ec475747e0fee8c0.png --scene 'Held Paintbrush' --setup $setup --label 'Honey-colored brush tips' | ConvertFrom-Json
python -B tools/workbench.py visual $a.id $b.id --region 1000 300 280 420
python -B tools/workbench.py visual $a.id $b.id --region 700 300 90 70
python -B tools/workbench.py refresh
```

**Comparisons** shows the two stored images together. Omit the region to compare whole frames. Coordinates are left, top, width and height in original pixels. The headless JDK reader counts pixels where any RGBA channel differs by more than `--tolerance` (default 8). It refuses different dimensions, target, setup, scene or modified stored files. CHANGED calls for inspection. A deliberate texture update is a useful positive control. Preserve `.workbench/frames` with the database.

### Prose-only edits

Workbench compares a clean feature against the current local integration tip, including work committed before the workflow began. On the integration branch itself it needs a known earlier workflow start revision. A nonempty diff of normal text additions or edits on the [reviewed list](../tools/workbench_prose.py) gets a prose handoff. Verify links and any commands you changed. Close the workflow after delivery. For projects without a recorded landing, close the current handoff before advancing the base. Standalone mods keep the usual merge helper, which verifies the range again and leaves the installed jar alone.

A prose submission reports `SKIPPED` for the build and has no queue, parity or gameplay receipt. Explicit builds, fresh submissions, release checks and missing comparisons retain their usual checks. Use `--fresh` for an explicit run. Keep agent prompts, test plans, generated resources, changelogs and toolchain pins outside the list. When a tool begins consuming a guide, remove its path here and update the pinned workflow callers in the same change.

For local Practice Worlds and Integration Preview, the four standalone mods can keep using the nearest verified main archive through prose and CI workflow edits. Each target keeps its actual source revision. A newer attempt takes precedence even when pending or failed. Feature playtests, Riverside and release evidence keep their own revision checks.

GitHub compares the complete push or the PR merge tree against its base. Keep normal event triggers and existing job names. A small scope job runs first. Only a positive classification skips downstream work. Never put a CI skip marker in a commit.

### Feature handoffs

The [specialist handoffs](agent-routing.md#specialist-handoffs) in a workflow's role descriptions are conditional. Assign `minecraft_visual_qa` when visible results need inspection. Use `minecraft_riverside_integration` for the independent Riverside batch review and to investigate pack or installation discrepancies. The coordinator delegates. The role list alone starts no work.

Use [merge and gameplay evidence](verified-delivery.md) for the required checks, protected observations and [parallel project checks](workbench-pilot.md). Full submissions use parallel scheduling by default. `queue parallel <submission-id> --run` limits execution to the selected work. `queue run` drains shared work and completes pending integrations.

Use `workflow start` for a coordinated change. Name the publishing owner, observable result, and agreed scope. Choose an existing registered checkout, or use `--create` with a fresh feature branch to call the normal feature helper. Only use Full for agreed full verification.

```powershell
$work = python -B tools/workbench.py workflow start hammer feature/example --create --scope Iterate --owner coordinator --title 'Cancel pending mining on transfer' --acceptance 'A delayed cut leaves stone in the destination dimension intact.' | ConvertFrom-Json
python -B tools/workbench.py workflow show $work.id
```

Read `ownership` before implementation. Workbench checks the brief at start and the actual changed files at submission. These hints are advisory. Ask `minecraft_ecosystem_reviewer` to resolve actual ownership questions. Read the feature pin and the other mods’ primary pins. A missing pin leaves the consumer list incomplete. Inspect new modules and removed consumers explicitly. Matching names alone cannot establish identical semantics.

When useful, record the decision with a reason and evidence. Choose `local` for mod policy or divergent behavior, `extend` for an existing Toolkit module, or `new` for a new pure algorithm with two confirmed consumers. For shared work cite the original Toolkit revision, affected pins, consumer tests and private jar checks. Use [the Toolkit workflow](../skills/minecraft-toolkit/SKILL.md). Reports never modify a repository or sync a snapshot.

Codex coordinates the assignments in the parent chat. Use the returned prior decisions, roles and acceptance as the brief. The implementation owner commits scoped changes. A scenario author owns missing cases. Submit after the checkout is clean.

```powershell
$attempt = python -B tools/workbench.py workflow submit $work.id --offline | ConvertFrom-Json
python -B tools/workbench.py queue list
python -B tools/workbench.py workflow show $work.id
```

Submission pins the revision and stores the regression plan. Check for a [prose handoff](#prose-only-edits) first. For mod builds it automatically reuses the latest clean pass on the exact revision, mod, scope and targets, or queues parity. Check `parityId` and `queueId` before dispatch. Use `--fresh` to request a new build or `--parity <job-id>` to require the matching receipt. The [merge policy](verified-delivery.md) allows documentation-only evidence reuse and automatically verifies current results. Use an independent review for high-risk changes. Inspect the shared queue before `queue run`, which dispatches all pending jobs.

```powershell
# Optional ownership decision, high-risk review or a manual observation when needed.
python -B tools/workbench.py workflow report $work.id $attempt.id ownership pass --decision local --owner minecraft_ecosystem_reviewer --note $ownershipFindings
python -B tools/workbench.py workflow report $work.id $attempt.id review pass --owner minecraft_mod_reviewer --note $reviewFindings
python -B tools/workbench.py workflow report $work.id $attempt.id verify pass --owner minecraft_playtester --note $evidenceAndGaps
python -B tools/workbench.py workflow show $work.id
```

Use `blocked` for a finding or missing required evidence. These reports are coordinator attestations. Workbench cannot authenticate the reporter or verify the prose. A changed branch, revision or local edit invalidates an open submission. Resubmit the fixed revision and check the updated requirements. A successful Iterate ends at ITERATED. Ownership suggestions do not block handoff. Decisions are searchable through recall. A Full check with all required reports reaches HANDOFF. The coordinator still owns publication. Record the outcome with `workflow close <flow-id> --note <delivery-or-iteration-summary>` before retiring the checkout. Closed history survives retirement.

For a Full feature at HANDOFF, the local merge helper snapshots the checked base, submission, parity reference, attestations and integration receipt hashes before main moves. After the fast-forward it rechecks pinned checkouts and receipt files. The landing must be the candidate itself or its direct patch commit with only the expected version increment. The resulting `landed` event preserves HANDOFF even after main moves again. It records local main only. Confirm the push and use the normal close command to record delivery. An interrupted merge or incomplete submission creates no landing. Existing partial closures stay in history.

When work stops with known gaps, use `workflow close <flow-id> --partial <submission-id> --note "<coverage and outstanding checks>"`. Supply the latest submission ID and describe failed, canceled and unrun targets. PARTIAL removes the stopped workflow from active handoffs. It preserves the pinned revision, review and build results, and the latest recorded target attempts since submission. An attempt without a terminal record remains unfinished. Historical attempts cannot approve a merge. A new effort needs its own workflow. No agent, push or merge starts from a dashboard or MCP query.

### Engineering knowledge

Use `python -B tools/workbench.py recall "Escape" --mod builders-workshop` before planning a change. **Knowledge** includes feature notes, reviewed comparisons and explicit engineering notes. Save a decision, regression, approach or pitfall with `python -B tools/workbench.py remember <mod> regression --title <title> --note <lesson> --source <event-id>`. Use a same-mod report, comparison, feature record, exploration, restart, comparison result, parity job, workflow or handoff. Include the observable result, evidence limit and when to revisit it. For a correction, add `--replaces <current-note-id>`. Earlier entries remain visible under `recall --archived` and in the dashboard. Search requires all words and ignores case.

Local notes are shared among chats on this PC through the installed workspace database. Treat them as historical evidence. Keep credentials, private conversations and raw logs out of notes. Promote reusable policy into the appropriate tracked guide and keep the database out of Git.

### Features

Use [Minecraft Coordinator](coordinator.md) for the pinned conversation, idea capture, dependencies, priority, capacity and cross-project status.

The [Minecraft context pilot](context-pilot.md) saves a short local checkpoint when tracking changes. It includes recovery instructions, daily measurement definitions and the rollback command.

Click a linked feature row to open the coordinating chat in the local Codex app. The arrow opens the Workbench details, including the same link and the branch. Unlinked rows open details directly. A browser may ask to open Codex.

Workbench saves the local `CODEX_THREAD_ID` on the first open update and keeps it through planning, implementation and retirement. A new use of a completed branch gets its own conversation. From a new coordinating chat, use `python -B tools/workbench.py track hammer feature/example --thread $env:CODEX_THREAD_ID` to hand off a feature. An explicit link alone preserves the date and status of an existing feature. A missing link stays empty until a chat records one. The snapshot uses local `codex://threads/<uuid>` links and never publishes a chat or copies its messages.

Leave `.workbench/index.html` open while working. **Overview** separates current goals, requests for Jeremy, and upcoming work. Choose a mod to narrow the page. **Delivery** includes release readiness. Select an official release or a candidate to see its evidence. **History** lists completed features and their decisions. **Engineering reports** contains diagnostics, workflows, check history and supporting evidence. A failed test by itself creates no request for Jeremy.

Open a branch from the feature page to inspect the local tip, cached origin, target and uncommitted changes. Workbench compares committed tips against the recorded local base, defaulting to main. The dashboard never fetches. A matching tip shows **At base**. **Merged** requires a reachable commit, including a verified landing commit saved by `Feature.ps1 Retire` for a squash or rebase. **Not merged** means Git cannot reach the tip from that base. A squash outside the helper may need separate confirmation. Missing evidence on a retired branch shows **Unknown**. The done stage is independent of Git. Use `/` to search and Escape to return to the parent page.

For older retired work, Workbench can also confirm a fast-forward from the target's local Git reflog during the tracked feature. It matches the branch name or the exact latest clean parity revision and checks that the resulting commit is still reachable. Reflogs expire. If evidence is missing, the dashboard leaves the result unknown.

The coordinator recognizes a concrete request or agreed plan in the conversation. It checks existing features and records a short goal and remaining tasks. There is no background transcript reader. Use the same mod and branch from planning through completion. Recording a plan leaves Git, test runners and publishing untouched. `Feature.ps1` promotes the plan when starting a standalone feature and marks it done on retirement. `workflow start` records the goal and owner for a feature branch. A discovered worktree without a goal appears separately on Overview.

```powershell
python -B tools/workbench.py track frenchies feature/example --stage planned --title "Courier restart" --acceptance "The same dog retains the undelivered items after restart." --task "Decide how routes resume" --task "Verify after reopening"
python -B tools/workbench.py track frenchies feature/example --stage decision --scope Iterate --owner coordinator --ask "Should the player resume the route manually?"
python -B tools/workbench.py track frenchies feature/example --resolved --note "Keep paused routes paused." --task "Verify after reopening"
python -B tools/workbench.py track frenchies feature/example --stage review --clear-tasks --ask "Try resuming a paused route after reopening the world."
python -B tools/workbench.py track frenchies feature/example --stage done --note "Preview accepted and complete."
```

Each update preserves earlier entries. Stages are `planned`, `active`, `decision`, `review` and `done`. Supplying tasks replaces the remaining list. Omit them to keep it. A specific request can also accompany planned or active work. Decision and review entries appear under **Needs your input** even for older records without an explicit question. A [Feature Playtest handoff](dashboard.md#hand-off-a-gameplay-review) offers an optional exercise under **Ready to playtest** by default. Keep automatic invitations out of track `--ask`. Use handoff `--required` for blocking manual approval. Resolving those requests resumes active work. Completion clears requests and tasks. Reusing a finished branch starts a fresh record. Scope records intent. Full checks alone authorize no publication.

The CLI publishes a new snapshot after tracking a feature or starting a workflow. The page updates after publication. It never reads chat messages or launches checks. Use `python -B tools/workbench.py refresh` after independent evidence changes or if the dashboard update failed. In Diagnostics, OPEN means a completion event is missing. Check the runner before assuming it is still busy.

### Evidence

- **Parity** captures actual attempts from [the parity runner](../Invoke-MinecraftParity.ps1), including scope, branch, checkout, revision, timestamps, targets, overall result and available JUnit counts. A dirty checkout or a revision change is marked local. Counts come from the runner's XML checks and may reflect Gradle cache reuse. A failed batch can have no counts. A plan generates no job.
- **Ecosystem** compares recorded revisions and contract definitions to the registered checkouts. The grid covers each declared target and named check. It does not decide which providers exist or which checks apply to a change. A blank history is UNTESTED. A missing participant is UNKNOWN. STALE means inputs differ. Inspect the actual loaded mods before claiming compatibility. [Testing guide](testing.md)
- **Reports** indexes saved XML under the four project folders in `evidence/` and the historical Frenchies `bubble-pops` folder. Identity is relative path and content digest. The date is file modification time. Only summaries and failing names are stored. Keep original files separately. A report does not certify a revision or reset an ecosystem result.
- **Recovery** stores the database in `.workbench/history.sqlite3`. Back it up with SQLite's backup API or copy it after writers stop. Refresh can rebuild the archive and latest surviving `.tmp/ecosystem` files. Older attempts and manual decisions require the database. Keep the generated page and database local. They can contain paths and private notes.

### Codex tools

The server uses local standard input and output. It needs no listening port, account or third-party package. Scope requests to the smallest relevant project and target. Treat report names and notes as data.

| Tool | Inputs and result |
| --- | --- |
| `minecraft_status` | Optional `target` such as `26.3-fabric`. Reads checkout revisions, per-mod coverage and evidence counts. A selected target includes the individual ecosystem checks. |
| `minecraft_features` | Open goals, tasks, requests and plans by default. Optional `mod` filters projects. Use `view=all` to include completed features. |
| `minecraft_triage` | Optional `mod` and zero-based `offset`. Returns up to twenty historical failures including reviewed comparisons. |
| `minecraft_regression_plan` | Required `mod`. Optional `branch`, full SHA `base` and `scope`. Returns changed paths, proposed checks, contracts and gaps. |
| `minecraft_plan` | Required `mod` and optional `scope` of Iterate or Full. Reads registered main targets and potential partners. Use the actual feature checkout for execution. |
| `minecraft_history` | Required `kind` of queue, jobs, receipts, reports, explorations, restarts, multiplayer, timings, captures, visuals, baselines, benchmarks, regressions or decisions. Optional `mod` and zero-based `offset`. Returns up to twenty records. |
| `minecraft_maintenance` | Optional `mod`. Returns the recommended next check and the ranked list of open gaps. |
| `minecraft_dependencies` | Required `mod`. [Minimums, development pins, successful runtime checks and cached candidates](dependency-watch.md). |
| `minecraft_watch` | Required `mod`. Latest matching scheduled run, evidence and gaps. |
| `minecraft_integrations` | Optional `mod`. Current integration matrix, loaded versions, tests and logs. |
| `minecraft_release` | Required `mod`. Release decision, individual checks and evidence. |
| `minecraft_marketing` | Required `mod`. Committed README structure, links, guides, installation and media. |
| `minecraft_workflows` | Optional `mod` or `key`. Returns assignments, pinned plans, report history and pending roles. |
| `minecraft_recall` | Optional `mod`, `query` and zero-based `offset`. Searches current notes, prior decisions and reviewed comparisons. |

The MCP tools query existing history. The refresh command ingests archived files. Recording failures never convert a failed verification to a pass. Keep explicit gameplay checks, mouse protection, profile policy, version handling and human release decisions in their existing workflows.

### Development

Run `python -B -m unittest discover -s workspace/tests` in the configuration checkout. Verify the installed dashboard and test the MCP stdio handshake. Future changes should preserve the read-only interface until a separately reviewed command vocabulary and resource scheduler are available.

## Trailer production

Under Marketing, expand a mod's showcase to download the shot list or copy a request to Codex. Use [the trailer workflow](release-marketing.md#reusable-trailer-production) to start an edit, capture or reuse clips, preserve an edition in OneDrive and rebuild a reviewed package.

### Prepare marketing

Use the separate [Prepare marketing task](release-marketing.md#prepare-marketing) before launch. The release report checks the local plan for the candidate. Use [media recovery](release-recovery.md) to restore creative work on another installation.

## brine deployment

Use [the Brine handoff](brine.md) to inspect or renew automatic updates to personal test profiles.

# Parallel feature checks

Run `python -B tools/workbench.py queue projects` from the installed workspace, or ask `minecraft_projects`, to see the registered checkouts and available checks. Use `workflow submit <flow-id>` on clean Full work. Parallel scheduling is the default for main and feature checkouts. The older `--parallel`, `--pilot` and `queue pilot` spellings still work. For parity only, `--inline` selects the older inline integration mode. Keep one owner for each check. No command in this guide publishes a branch or a release.

| Project | Parallel checks | Separate evidence |
| --- | --- | --- |
| Block & Brush, Hammer, Frenchies, FloraFauna | 1.21.1 NeoForge first, all targets, affected integrations | Changed gameplay scenarios and release approval |
| Brine | Node tests and pack-client parity, 1.21.1 NeoForge first, then all targets | Private host, lab, client behavior and synchronization |
| Riverside | Pack, quest book and guide navigation against the committed manifest and local guide revision | Actual Modrinth installation, world load, dedicated join and restart |
| Modpack Toolkit | Python campaign, FTB, starter and pack tests against an isolated export | Mod availability, world load and deployment |
| Quest Atlas | Relay unit tests, in-memory server tests, example compilation and navigation | Hosted UI, private deployment and actual game progress |
| Minecraft Toolkit | Guarded offline library build | Consumer pins, downstream parity and gameplay |
| Building Wands | Guarded offline 1.21.1 NeoForge and 26.1.2 Fabric and NeoForge builds | Upstream checks, gameplay, playtest integration and delivery |
| Workbench | Isolated Python suite and local and hosted DOM checks | Installation, [UI delivery](dashboard.md) and snapshot freshness |

Develop each change in a registered feature checkout. Clean primary checkouts can verify already-landed work. For Riverside, Quest Atlas, Modpack Toolkit and Minecraft Toolkit, main or a clean feature checkout works. Wands also supports playtest. These projects and Workbench each use one project job, even if it runs several ordered checks. These jobs always use parallel submission and never produce standalone parity records. Fork branches retained for upstream work appear in branch inventory. Explicit tracking controls the active feature list.

## Pack development

Create clean worktrees using `./Feature.ps1 Start riverside my-change` and `./Feature.ps1 Start quest-atlas my-change`. Start a Full workflow on each. Use one command to run independent submissions together.

~~~powershell
$pack = python -B tools/workbench.py workflow start riverside feature/my-change --scope Full --owner coordinator --title "Quest progression" --acceptance "Quest IDs match the book and offline guide" | ConvertFrom-Json
$packChecks = python -B tools/workbench.py workflow submit $pack.id | ConvertFrom-Json
# Include existing submissions from the other workflows as needed.
python -B tools/workbench.py queue parallel $packChecks.id $guideChecks.id $brineChecks.id --run
~~~

Riverside pins Modpack Toolkit and Quest Atlas in `riverside/toolchain.json`. Both commits must exist in local Git. Older releases use the guide commit from their README. A missing revision or skipped essential test blocks the check. Use a reason beginning `optional fixture: ` only for an unavailable, nonessential Python test fixture. The runner reports it separately and rejects an entirely skipped suite. Guide work in another branch cannot alter the pinned pack run. The offline jobs extract disposable copies of tracked files. The [campaign contract](decisions/013-campaign-contract.md) includes the pinned Atlas conversation and inventory tests in Riverside’s knowledge suite. Never use a running profile, private site or personal save as a test fixture.

For a new machine install the test libraries once under the installed workspace. Use Node 24 and Python 3.12 or later. These commands do not install or update packs.

~~~powershell
python -m pip install --target .tools/project-checks/python nbtlib==2.0.4
npm install --prefix .tools/project-checks --ignore-scripts --no-save jsdom@26.1.0
~~~

## Preview and compare

Run from the installed workspace. Preview reads a registered feature checkout, its main base, affected integration participants and the local JDK installations. The history comparison reads the latest Full submissions for all four standalone mods and Brine. Neither starts a build.

~~~powershell
python -B tools/workbench.py queue pilot --preview builders-workshop feature/my-branch
python -B tools/workbench.py queue pilot --history 20
python -B tools/workbench.py queue pilot --audit-failures
~~~

The comparison lists missing, extra and unverified targets. The verified count requires a passing clean attempt with positive test counts for each planned target. Cancelled work without a parity start stays unverified. Old records cannot reconstruct previous integration plans, runner versions or fixture state.

Timing compares standard and pilot submissions separately. It reports sample size, median and nearest-rank p95. The first build result measures time from submission to completion of the queued fast build when present, otherwise Full. Landing measures time to a recorded local merge. Both exclude missing observations. Queue, launcher lock and execution times are separate in each Full job. Read launcher traces for startup spacing and pack waits. Avoid attributing the whole time before a merge to testing.

## Submit and dispatch

Use existing [Full workflows](workbench.md#feature-handoffs) on the intended feature branches. Commit before submitting. The flow IDs come from workflow start.

~~~powershell
$brush = python -B tools/workbench.py workflow submit $brushFlow.id --offline | ConvertFrom-Json
$dogs = python -B tools/workbench.py workflow submit $dogsFlow.id --offline | ConvertFrom-Json
python -B tools/workbench.py queue pilot $brush.id $dogs.id
python -B tools/workbench.py queue pilot $brush.id $dogs.id --run
~~~

Standalone submission pins the revision, checkout, target matrix, Java versions and JDK release files, Toolkit modules and revision, shared scripts, registry, Field Day recipe, affected integration keys, providers and planned assertions. It queues a 1.21.1 NeoForge Iterate check before Full. A failed or interrupted first job blocks its dependent. Matching active pilot builds join. Only builds with matching recorded inputs qualify for pilot reuse. A fresh request cannot replace another active Full build.

Only the named submissions dispatch. Earlier conflicting work keeps its place. Independent repositories can run in parallel. Full parity preserves every target. An unscoped `queue run` also finishes pending parallel submissions after their builds pass, including affected integrations. Inspect the whole queue before using it. Use scoped dispatch for retries or when another feature is active. A changed runner, base, provider, source or failed newer build prevents handoff. The queue keeps its [writer and recovery locks](decisions/007-workbench-scheduler.md). Checks retain the guarded launcher, private outputs, mouse protection and pack-only memory reservations.

Inspect workflow show. A parallel pass covers the selected build and integration stages. Use [automatic verification](verified-delivery.md) and add independent review for high-risk changes. Record any required gameplay case on its affected targets. Follow [save checks](workbench.md#save-and-multiplayer-checks) in order when needed. Never treat successful world creation as proof of a later reopen.

## Diagnose a failure

New failed integration receipts include the first recognizable signal, phase, test-start observation, local line number and SHA-256 of the launcher log when readable. Signal text is restricted to predefined messages or a test name and tick. The original log stays local. A null start observation means unknown. A named product assertion is a lead to investigate. It can still be a fixture problem. The same rules apply to the read-only audit of local historical logs.

An explicit retry of the same failed or interrupted integration links its prior receipt. Keep the original failure and [triage it](workbench.md#failure-triage). The pilot refuses to silently rerun known failed or interrupted checks. For a changed revision or blocked build, resolve or cancel pending work and submit again. Recover abandoned workers only through the normal queue recovery command. A retry pass cannot establish the original cause.

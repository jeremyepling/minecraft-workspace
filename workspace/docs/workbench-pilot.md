# Parallel feature checks

Use this opt-in pilot for clean Full feature branches of Block & Brush and Frenchies. Normal submissions still run integrations inline. Keep one owner for each check. No command in this guide publishes a branch or a release.

## Preview and compare

Run from the installed workspace. Preview reads a registered feature checkout, its main base, affected integration participants and the local JDK installations. The history comparison reads the latest Full submissions for both pilot mods. Neither starts a build.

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
$brush = python -B tools/workbench.py workflow submit $brushFlow.id --pilot --offline | ConvertFrom-Json
$dogs = python -B tools/workbench.py workflow submit $dogsFlow.id --pilot --offline | ConvertFrom-Json
python -B tools/workbench.py queue pilot $brush.id $dogs.id
python -B tools/workbench.py queue pilot $brush.id $dogs.id --run
~~~

Submission pins the revision, checkout, target matrix, Java versions and JDK release files, Toolkit modules and revision, shared scripts, registry, Field Day recipe, affected integration keys, providers and planned assertions. It queues a 26.3 Fabric Iterate check before Full. A failed or interrupted first job blocks its dependent. Matching active pilot builds join. Only builds with matching recorded inputs qualify for pilot reuse. A fresh request cannot replace another active Full build.

Only the named submissions dispatch. Earlier conflicting work keeps its place. Independent repositories can run in parallel. Full parity preserves every target. The ordinary queue can also run the two build steps. Only the pilot command records pilot completion after verifying affected integrations. A changed runner, base, provider, source or failed newer build prevents handoff. The queue keeps its [writer and recovery locks](decisions/007-workbench-scheduler.md). Checks retain the guarded launcher, private outputs, mouse protection and pack-only memory reservations.

Inspect workflow show. A pilot pass covers the selected build and integration stages. Supply the separate review and verification reports for the actual gameplay acceptance case. Follow [save checks](workbench.md#save-and-multiplayer-checks) in order when needed. Never treat successful world creation as proof of a later reopen.

## Diagnose a failure

New failed integration receipts include the first recognizable signal, phase, test-start observation, local line number and SHA-256 of the launcher log when readable. Signal text is restricted to predefined messages or a test name and tick. The original log stays local. A null start observation means unknown. A named product assertion is a lead to investigate. It can still be a fixture problem. The same rules apply to the read-only audit of local historical logs.

An explicit retry of the same failed or interrupted integration links its prior receipt. Keep the original failure and [triage it](workbench.md#failure-triage). The pilot refuses to silently rerun known failed or interrupted checks. For a changed revision or blocked build, resolve or cancel pending work and submit again. Recover abandoned workers only through the normal queue recovery command. A retry pass cannot establish the original cause.

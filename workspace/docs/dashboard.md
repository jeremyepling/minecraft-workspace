# Dashboard delivery

Workbench owns both the local engineering dashboard and the owner-only hosted dashboard. Record UI work against `minecraft-workspace`. In Map, choose Workbench or the UI badge to compare the hosted build to the expected build and inspect recent deployments. The Live indicator refers to snapshot freshness.

For a visual change, give `minecraft_visual_qa` the affected screen captures and acceptance criteria. Include a narrow view for responsive changes and the relevant interaction states. Preserve local privacy. Verify navigation and behavior separately.

For the optional **All**, **General** and **Minecraft** filters on the PC, see [Local projects](general-projects.md).

## Which build is installed?

Open **Delivery** in the sidebar or follow the `#delivery` link. The default **Summary** shows the installed state, next step and official release for each mod. Nightly warnings appear separately from delivery status. Choose **Table** for **Integration Preview** and **Riverside installed**. Both compare the installed 1.21.1 NeoForge JAR for each mod against the same clean local main build. The [automatic updater](decisions/017-integration-preview.md) keeps Integration Preview on verified primary builds. Workbench reads Riverside from its registered Modrinth instance and leaves the installation unchanged. Select **Matches main**, **Differs from main** or the reason a comparison is unavailable to see the same evidence as Map. Workbench reads each enabled JAR by mod ID and compares its full SHA-512. The version and short Git revision help identify the build. Several revisions can produce identical bytes.

The local view checks live feature worktrees and distinguishes current matches from older builds. Local edits, missing clean builds, conflicting hashes for one revision, duplicate JARs and unreadable profiles prevent a definite answer. A snapshot more than 15 minutes old is marked **At last update**. Refresh Workbench to check again.

Clean queued and direct parity receipts identify builds. Direct Gradle handoffs also record the source revision and checksum under the PC's private Workbench data when the branch and revision stay clean through packaging. A standalone checksum marker cannot establish the source revision. These observations grant no verification or release approval.

**Feature Playtest** compares a separate enrolled feature installation with that feature's current build. **Practice Worlds** provides exercises on verified main builds. The status below each row shows the Riverside watcher status against published main. When the watcher has no observation, Workbench displays the last fetched `origin/main`. If the watcher says **Current** and Riverside says **Differs from main**, the installed version is current but the JAR bytes differ. Select the Riverside result for matching revisions and hashes. The owner-only comparison carries the main version, revision and a fixed result. Feature matches, hashes and isolated installation details stay on this PC.

## Delivery evidence

Use **Graph** to trace the paths within each mod. Both views use the same data, project filter, search and evidence pages. The arrows describe dependencies. They do not certify that an open feature has landed. Isolated Feature Playtest can precede Full. Only a current local review with a matching isolated installation offers a launch on Delivery. The existing launch handler rechecks the world before opening it. The hosted view directs reviews to the PC.

**Verified main** requires a clean main revision, a matching Full parity receipt and a single recorded artifact digest. Each clock starts at the first recorded non-cancelled queue entry or direct parity start for the same branch, commit and 1.21.1 NeoForge target. **Playable** uses the first successful artifact receipt. **Full** uses the first complete Full receipt. A later failure changes the status while those historical durations remain measurements of the first passes. Feature build times use their own inputs. Workbench never adds times across an inferred merge or patch bump.

**Riverside approved** reads the pending or last installed batch, checks the named pack job and committed manifest, and shows each approved pin. **Riverside installed** compares the live JAR with that pin using SHA-256 and with local main using SHA-512. Last install identifies the last successful batch. It cannot establish the current contents of a profile. **Install time** ends at the installation receipt write and requires a changed input with the exact source job, revision and hashes. Carried pins, overwritten receipts and ambiguous inputs can leave times unknown.

**Nightly** uses the last completed night run, including recorded reuse and missing provider coverage. Superseded inputs need another run. Brine has separate pack-client checks outside the standalone suite. The Riverside nightly result opens the pack's Map evidence. The absence of a completed report leaves health unknown.

**Official release** shows the latest stable published GitHub release as of the displayed observation. A tag, a readiness report, a merge or a private pack install cannot establish publication. From the installed workspace, run `python -B tools/workbench_delivery.py --observe-releases` and then `python -B tools/workbench.py refresh` to update this observation. The observer reads only GitHub release metadata through the authenticated CLI. Normal rendering stays offline. Select a release cell or a **Release readiness** row to inspect publication separately from the candidate and its checks. The GitHub link on that page opens the repository's public releases.

## Edit and test

Edit the shared template and map in `workspace/dashboard/worker`. Keep PC-only controls inside the local sections of view.html. The compiler removes those sections before any upload. The private service accepts a reduced snapshot. Local reports and settings must never enter a UI template or the public Git tree.

From the installed workspace, `python -B tools/workbench.py refresh` regenerates the local page. In a feature checkout run the dashboard and site tests in workspace/tests, then [the JavaScript checks](../dashboard/README.md). Commit UI changes on a named branch. Merge after the checks pass. Install Workbench as usual for local tools, watcher or compiler changes. Only the shared template, map script and map CSS are UI release inputs.

## Navigation

Use the breadcrumbs or browser Back to return from feature, branch, repository and release pages. **Delivery** summarizes verified main builds, matches in Integration Preview and Riverside, and candidate readiness for the current filters. Profile matches count completed comparisons. Unconfirmed results appear separately. Readiness counts only assessed candidates. Overview filters include **Current** for passive monitoring, **Upcoming** for plans, **Parked** for deferred work and **History** for completed work. **Needs your input** puts decisions and reviews before **Suggested next**. Suggested plans are optional. A worktree without a recorded goal or next task can already have a conversation. Use its **Set a goal** row to decide whether to continue, park or retire it. **Ready to playtest** stays separate. Collapse **Minecraft** and **General** independently in the sidebar. The browser remembers each setting.

## Practice Worlds

Open **Practice Worlds** in the local sidebar. Choose **Launch** next to a world to play its verified main build. Open the world name for exercises, equipment, instructions, retry steps and missing stations. The separate **Feature Playtest** button on a review starts that feature's exercise. Save and Quit to resume. A changed build or exercise gets a fresh save. The old save and personal profiles stay intact. The hosted dashboard has neither control.

The [practice guide](test-worlds.md) shows the physical controls. Open a station to see the priority calculation. A player request carries 12 points, a manual failure 12, a failure in the history 8, irreversible edits 5, persistence and multiplayer 4 each, a known regression 4, linked changes and outstanding manual checks 3 each, interaction or missing automated checks 2 each. Matching names suggest related work. A passing JUnit class cannot prove the full exercise. Only a separate personal observation counts as a manual result.

Use the installed workspace for these commands. The plan and expanded station show the world identity needed to record a result. The plan and draft commands are read-only. See [station authoring](practice-stations.md) for a worked example. Record a result only after observing that exact build and world.

```powershell
python -B tools/workbench_practice.py plan
python -B tools/workbench_practice.py draft hammer feature/example
python -B tools/workbench_practice.py record hammer quarry pass --revision $fullMainRevision --world $worldIdentity --note 'Walkable cut matched the preview.'
python -B tools/workbench_practice.py refresh --mod hammer
```

**Minecraft Workbench Site Sync** checks one environment per cycle, waiting three minutes between attempts. The worker uses the least recently checked environment and logs locally to `.workbench/practice.log`. Run refresh without a mod for immediate catch-up. Standalone server templates belong under `manual-playtests/frenchies-field-day/runtimes/<game>-<loader>` with the accepted EULA and matching libraries. Existing 1.21.1 NeoForge and 26.3 Fabric templates are also recognized. Fabric needs its API in mods. Missing servers appear with the exact version in each expanded record. No server or pack is downloaded.

### Hand off a gameplay review

**Ready to playtest** offers current optional builds with a short exercise. Handoff uses this intent by default. Use `--ask` on the handoff to describe what to try and what should happen. Let verification continue. The local page offers **Feature Playtest**. The private site shows only the invitation and exercise. Use the Workbench PC to play.

**Needs your input** holds decisions, required reviews and blocking manual checks. Add `--required` to handoff when Jeremy must respond, or use `workbench.py track` with `--ask` for a request without a world. An existing request takes priority and keeps its wording and tasks. Use `track ... --resolved` when answered or to withdraw a preview. Updating the feature expires the link. Repeat handoff after an update to offer a fresh one. A failed refresh, superseded build or expired link cannot promote an invitation to a request.

Use a passing clean 1.21.1 NeoForge parity queue ID and the final action and expected result. The handoff selects the station from the ask and feature title. Specify `--exercise` to choose it directly. Either pass a matching closed `--archive`, pass a configured `--runtime`, or omit both for automatic preparation. Re-run with the new ID after each feature revision.

```powershell
python -B tools/workbench_playtest.py handoff $parityJob --exercise hut --ask 'Place the roof and check the outline.'
python -B tools/workbench_playtest.py check $playtestLink
```

Report ready only after the command prints `Playtest ready` with the verified link. A changed review or worktree expires the previous link. If the profile is busy, close it and retry. For a stale or missing save, inspect the [enrollment rules](decisions/016-practice-worlds.md) and rerun preparation. Never replace an unmarked save. Ordinary dashboard refresh and browser links cannot prepare worlds.

If a check reports missing game options registration, repeat the handoff for the same build, exercise and request. For a main world, use `workbench_practice.py refresh --mod` with its mod key. Preparation adds missing Modrinth sync preferences from the launcher's defaults without replacing the world or resetting existing choices.

## Automatic delivery

The existing Windows task **Minecraft Workbench Site Sync** runs while signed in. Its publisher checks local main and the GitHub tracking ref every 15 seconds and periodically checks GitHub main, normally within five minutes. A push that follows the local merge may take until the next poll. The PC needs network access, Git, Python, Node 24, jsdom 26.1.0 in workspace/.tools/project-checks/node_modules and the existing owner service credential in Windows Credential Manager. The process catches up after a restart. Keep snapshot Git reads windowless. For refresh and tests the pythonw task launches python.exe with CREATE_NO_WINDOW so nested Git calls inherit an invisible console. When the task cannot find Node on PATH it uses the current Codex runtime selected on this PC. No GitHub secret, public artifact or model job is required.

The publisher reads only the three UI files from a verified GitHub main commit. It never uploads uncommitted edits or feature branches. It skips unchanged hosted HTML, including local-only edits. It compiles a disposable Worker with installed tooling and runs private-data filtering, server, rollback and DOM checks using synthetic data. It rechecks main, then stages a static page through the authenticated service. The Worker never evaluates the template as server code. A browser cannot submit a release.

The publisher checks the live build ID and compares the served document with the tested template after separating the two dynamic JSON fields. A hosting edge loader can follow the closing HTML tag. All authored bytes are checked. A mismatch rolls back. A disconnected publisher leaves a trial that expires after two minutes. The previous verified UI remains available as a fallback. The Worker stores release history separately from snapshots. A failed trial will not loop on the same revision. Fix the issue on a new branch and merge, or revert the UI commit. Keep the last good snapshot during recovery.

Use `python -B tools/workbench_site.py --status` for a read-only check. See .workbench/ui-deploy.json for the last observation and .workbench/site-sync.json for sync. To reconcile immediately use `python -B tools/workbench_deploy.py`. It can publish only the current main UI. Pause both loops with the existing Site sync task if needed.

## Hosting service changes

Handler code, migration SQL, credentials and Site access are outside automatic UI delivery. Use the Sites workflow for these changes. Open the existing owner-only project and preserve its identity, storage bindings, applied migrations and audience. Generate worker/index.js from Workbench. In the isolated hosting checkout stage that file, the matching dashboard source and scripts, and additive migrations. Retain its private hosting manifest. Run the Worker tests, node scripts/package.mjs and node scripts/validate-artifact.mjs there before private deployment. Verify the UI and snapshot readback afterward. Keep credentials and Site-specific settings out of the public repository. The host's managed release copy is generated from Workbench.

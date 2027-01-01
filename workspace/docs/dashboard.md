# Dashboard delivery

Workbench owns both the local engineering dashboard and the owner-only hosted dashboard. Record UI work against `minecraft-workspace`. In Map, choose Workbench or the UI badge to compare the hosted build to the expected build and inspect recent deployments. The Live indicator refers to snapshot freshness.

Overview shows Riverside promotion for each of the four gameplay mods. Latest development comes from the watcher's published main observation or the last fetched `origin/main`. Installed versions come from enabled JAR metadata in the 1.21.1 NeoForge preview and registered Riverside profiles. The promotion status and blocking diagnosis come from the Riverside watcher. A version mismatch appears when the watcher reports a current or installed promotion and the observed Riverside version differs. Only recognized states, versions, revisions, retry times and fixed diagnosis summaries go to the owner-only dashboard.

## Edit and test

Edit the shared template and map in `workspace/dashboard/worker`. Keep PC-only controls inside the local sections of view.html. The compiler removes those sections before any upload. The private service accepts a reduced snapshot. Local reports and settings must never enter a UI template or the public Git tree.

From the installed workspace, `python -B tools/workbench.py refresh` regenerates the local page. In a feature checkout run the dashboard and site tests in workspace/tests, then [the JavaScript checks](../dashboard/README.md). Commit UI changes on a named branch. Merge after the checks pass. Install Workbench as usual for local tools, watcher or compiler changes. Only the shared template, map script and map CSS are UI release inputs.

## Automatic delivery

The existing Windows task **Minecraft Workbench Site Sync** runs while signed in. Its publisher checks local main and the GitHub tracking ref every 15 seconds and periodically checks GitHub main, normally within five minutes. A push that follows the local merge may take until the next poll. The PC needs network access, Git, Python, Node 24, jsdom 26.1.0 in workspace/.tools/project-checks/node_modules and the existing owner service credential in Windows Credential Manager. The process catches up after a restart. Keep snapshot Git reads windowless. For refresh and tests the pythonw task launches python.exe with CREATE_NO_WINDOW so nested Git calls inherit an invisible console. When the task cannot find Node on PATH it uses the current Codex runtime selected on this PC. No GitHub secret, public artifact or model job is required.

The publisher reads only the three UI files from a verified GitHub main commit. It never uploads uncommitted edits or feature branches. It skips unchanged hosted HTML, including local-only edits. It compiles a disposable Worker with installed tooling and runs private-data filtering, server, rollback and DOM checks using synthetic data. It rechecks main, then stages a static page through the authenticated service. The Worker never evaluates the template as server code. A browser cannot submit a release.

The publisher checks the live build ID and compares the served document with the tested template after separating the two dynamic JSON fields. A hosting edge loader can follow the closing HTML tag. All authored bytes are checked. A mismatch rolls back. A disconnected publisher leaves a trial that expires after two minutes. The previous verified UI remains available as a fallback. The Worker stores release history separately from snapshots. A failed trial will not loop on the same revision. Fix the issue on a new branch and merge, or revert the UI commit. Keep the last good snapshot during recovery.

Use `python -B tools/workbench_site.py --status` for a read-only check. See .workbench/ui-deploy.json for the last observation and .workbench/site-sync.json for sync. To reconcile immediately use `python -B tools/workbench_deploy.py`. It can publish only the current main UI. Pause both loops with the existing Site sync task if needed.

## Hosting service changes

Handler code, migration SQL, credentials and Site access are outside automatic UI delivery. Use the Sites workflow for these changes. Open the existing owner-only project and preserve its identity, storage bindings, applied migrations and audience. Generate worker/index.js from Workbench. In the isolated hosting checkout stage that file, the matching dashboard source and scripts, and additive migrations. Retain its private hosting manifest. Run the Worker tests, node scripts/package.mjs and node scripts/validate-artifact.mjs there before private deployment. Verify the UI and snapshot readback afterward. Keep credentials and Site-specific settings out of the public repository. The host's managed release copy is generated from Workbench.

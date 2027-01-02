# Brine release and deployment

brine ships a client companion to the personal test profiles. The registry key is `brine`. Its standalone 26.3 Fabric lab keeps the original menu, MCPFabric, world and authenticated local bridge. Use the [Brine player guide](https://github.com/jeremyepling/brine/blob/main/docs/pack-voice.md) for controls.

## Publish a pack revision

1. Use an isolated feature branch and a Full Workbench workflow. The merge helper increments `pack-client/version.txt` for shipped client and pack listener changes unless the feature already raised it. Run the Brine Node suite and guarded `scripts/Build-PackClient.ps1` for 1.21.1, 26.1.2, 26.3 and 26.4.1 with both loaders. Check the affected gameplay in private test worlds. The jar format is `brine-<minecraft>-<loader>-<version>.jar`.
2. After a passing Full workflow handoff run `./Build-PlaytestMod.ps1 brine -MergeFrom feature/example`. This fast-forwards main, applies the patch and checks all eight targets again on the final revision. Push that verified main once and check its GitHub SHA. Keep local main clean. Main patch is a fallback for direct pushes.
3. On first setup from the installed workspace run `./Sync-Brine.ps1 -InstallTasks`. Both tasks use the PC maintenance windowless PowerShell 7 launcher when installed. Otherwise install Python with pythonw.exe for windowless startup. The current user's scheduled tasks check at login and every two minutes. One updates profiles when the published local Brine main changes. The other runs the voice listener using the installed snapshot. No automatic Git checkout, pull, merge or remote publication occurs.
4. Check `./Sync-Brine.ps1 -Status` and the Brine checkout's ignored `local/pack-deploy/latest.log`. Match the installed revision and each destination checksum. If blocked close Minecraft and allow another check. For an immediate retry run `./Sync-Brine.ps1 -Force`. Disable the two brine tasks in Task Scheduler to suspend the service.

### Verify startup after signing in

Voice runs in the interactive Windows session. After a reboot, sign in normally.
Run `./Sync-Brine.ps1 -Status` and look for one listener on the installed
revision. A running scheduler entry alone cannot confirm that Node started.
The existing two-minute trigger retries after an exit. An idle listener leaves
the microphone closed.

If no listener appears, run `./Start-BrineTask.ps1 -Check` and inspect
`brine/local/pack-deploy/voice-error.txt` for recent errors. The launcher uses
executables on PATH or the newest matching installed Codex package under
`%ProgramFiles%\WindowsApps`. For a nonstandard location, make Node and
Codex available on the Windows user PATH. The scheduled launcher avoids the
AppX InstallLocation lookup that blocked the voice task on this PC.

### When a profile is busy

Scheduled deployments cache each validated game and loader build under the published revision in `local/pack-deploy/<revision>/artifacts`. A retry checks SHA-512 before reusing a jar. An invalid or missing snapshot is restored from the matching Full main archive. Already verified destinations and unchanged exports skip installation. Manual builds continue to compile the selected source checkout.

A running personal profile stays untouched. The next scheduled check rereads enrollment and the launcher target before installing under the same `.playtest-builds/sync.lock` byte lock used by Riverside repair. The previous voice host remains active until every client matches. For ordinary standalone playtests, Windows file locks queue a validated jar. The worker rechecks the original file and queued checksum before installation. A newer request for the same profile and mod takes precedence over a slower earlier build. A queued message means the game still has the previous build.

## Profile boundaries

`./Build-PlaytestMod.ps1 brine` checks [Integration Preview](decisions/017-integration-preview.md) against the published 1.21.1 NeoForge deployment. `-AllProfiles` also updates 26.3 Fabric, 26.1.2 Fabric and NeoForge, enrolled personal profiles and matching existing test exports. Riverside is listener-only for Brine sync. The [Riverside watcher](decisions/015-riverside-updates.md) verifies all five local mods through the same pack checks and idle delivery. A main merge alone never updates Riverside. The [repair handoff](decisions/014-riverside-repair.md) keeps a profile-specific copy of each installed local build.

The deployment helper snapshots the Windows speech, item and Codex scripts privately. One Windows listener matches each installed client by SHA-512 to its published snapshot and closes old sessions before switching. An unknown client gets no host. Keep earlier snapshots while a pack still uses them. Only the jar goes into client overrides. Local settings stay in the Brine checkout under `local/pack-voice`. An export on another PC requires a separately configured host. A pack with no matching host cannot execute repository operations. The voice host uses a foreground Java process and a fresh in-world session. A request to give items is checked again by the integrated server.

Run the Python tests for ecosystem, ecosystem exports, profile names, refresh_local_mods and brine_profiles in the workspace. Verify one enabled jar by mod ID and SHA-512 after deployment. Use the normal release workflows for the four gameplay projects. Brine has no toolkit pin or Stonecutter checkout.

## Common workflows

From the installed workspace use the same commands as the gameplay mods.

    ./Feature.ps1 Start brine example
    ./Get-MinecraftStatus.ps1 -Offline -Mod brine
    python -B tools/workbench.py plan brine --scope Full
    python -B tools/workbench.py regress brine --branch feature/example --scope Full
    ./Invoke-MinecraftParity.ps1 -Checkout ../brine-worktrees/example -Scope Full

Use the normal track, workflow, queue, notes and metrics commands with the key brine. The main checkout lives at ../brine. Workbench discovers targets from pack-client/shared.gradle, checks the shared version contract and invokes the mod's own build script. A Full check runs the Node tests once, then verifies JUnit, package manifests, entry points and version metadata on eight targets. Iterate uses 1.21.1 NeoForge. The queue pins revisions and caches verified jars. Client checks need a separate receipt. The context fixture in scripts/check-pack-context.py targets 1.21.1 NeoForge. Report other gameplay targets as unverified unless exercised.

For an isolated Brine Feature Playtest run `python -B tools/brine_release.py feature QUEUE_ID` with a clean feature PASS. Use the returned private directory and matching host scripts with the context fixture and a disposable save. Set BRINE_VOICE_STATE and BRINE_HISTORY_DIR inside that directory. Never enroll this directory or use a live campaign save. This client-only fixture has no Field Day station.

Old feature receipts remain searchable. Close Minecraft before switching Brine hosts. Preserve local/ and the per-user .brine journal. Install the renamed tasks after the published checkout is in place. Check the new host and profile receipts before retiring old tasks. The backup jars must stay outside mods folders.

## Connect a personal profile

On this PC, add the matching brine client jar to a Modrinth or CurseForge pack. Keep the standard jar name. Launch the pack normally. Within about two minutes the scheduled task connects the pack to the shared text and voice listener. Minecraft needs a restart to load a newly added jar. If the jar is already loaded, leave the game open while the listener connects.

Workbench checks direct children of %APPDATA%\ModrinthApp\profiles (or PLAYTEST_PROFILES_DIR), C:\Minecraft\CurseForge\minecraft\Instances and %USERPROFILE%\curseforge\minecraft\Instances. It reads the installed game and loader from the launcher. It requires one enabled brine jar matching a local pack-client build or a successful clean Workbench parity receipt by SHA-512. An unfamiliar build, unsupported target, duplicate, redirected folder or install in progress is skipped. Discovery reads launcher metadata and mods, never saves. The three built-in profiles keep their established paths.

Automatic entries get a stable key based on the local folder. They participate in brine updates while enabled. Disabling or removing the jar drops the automatic connection on the next scan. Re-enabling it restores the connection. A profile change can reuse the deployed listener offline. A new deployment still requires a verified published revision.

For diagnostics run these commands from the installed workspace. The first lists additional profiles. The second triggers the normal check immediately.

    python -B tools/playtest/brine_profiles.py list
    ./Sync-Brine.ps1

### Optional names and exclusions

Explicit registrations in %USERPROFILE%\.brine\profiles.json take precedence, including Riverside. Riverside keeps its Windows listener registration, while its approved private pack controls installation and repair. Other explicit registrations stay managed even when the jar is missing. Use register for a custom name, first installation or to restore a previously excluded folder. Keep the ModrinthApp path through the profiles junction so the updater reads the correct app.db.

    python -B tools/playtest/brine_profiles.py register riverside "$env:APPDATA\ModrinthApp\profiles\Riverside-0.1.1"

To disconnect a profile permanently use remove with the key shown by list. This excludes its folder in %USERPROFILE%\.brine\excluded-profiles.json and leaves mods, history and saves in place. Remove an explicit entry before moving or deleting the folder.

    python -B tools/playtest/brine_profiles.py remove riverside
    ./Sync-Brine.ps1

In a focused private singleplayer world wait for the greeting. Try /brine help and then close chat and hold F8 to ask where you are. Release to send. Check the matching host PID, client version and an actual reply. A simulated speech test does not establish microphone operation. For another PC distribute a matching client and companion with a local connection prompt. Never ship personal enrollment, account credentials or Workbench update permissions.

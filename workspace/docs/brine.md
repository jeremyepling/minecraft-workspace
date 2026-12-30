# brine deployment

brine ships a client companion to the personal test profiles. The registry key is `brine`. Its standalone 26.3 Fabric lab keeps the original menu, MCPFabric, world and authenticated local bridge. Use the [Brine player guide](https://github.com/jeremyepling/brine/blob/main/docs/pack-voice.md) for controls.

## Publish a pack revision

1. On a Brine feature branch update `pack-client/version.txt` for shipped client changes. Run the Brine Node suite and guarded `scripts/Build-PackClient.ps1` for 1.21.1, 26.1.2, 26.3 and 26.4.1 with both loaders. Check the affected gameplay in private test worlds. The jar format is `brine-<minecraft>-<loader>-<version>.jar`.
2. Push the feature, integrate the verified revision into Brine main and verify the remote SHA. Keep local main on that revision with clean pack-client and script sources. A local change to the independent lab launcher Start-Chat.ps1 does not participate in pack deployment.
3. On first setup from the installed workspace run `./Sync-Brine.ps1 -InstallTasks`. Both tasks use the PC maintenance windowless PowerShell 7 launcher when installed. Otherwise install Python with pythonw.exe for windowless startup. The current user's scheduled tasks check at login and every two minutes. One updates profiles when the published local Brine main changes. The other runs the voice listener using the installed snapshot. No automatic Git checkout, pull, merge or remote publication occurs.
4. Check `./Sync-Brine.ps1 -Status` and the Brine checkout's ignored `local/pack-deploy/latest.log`. Match the installed revision and each destination checksum. If blocked close Minecraft and allow another check. For an immediate retry run `./Sync-Brine.ps1 -Force`. Disable the two brine tasks in Task Scheduler to suspend the service.

## Profile boundaries

`./Build-PlaytestMod.ps1 brine` updates 26.3 Fabric. `-AllProfiles` also updates 26.1.2 Fabric and NeoForge, the personal Create Ultimate Selection 2 client, and matching existing test exports. `-UltimateSelection` targets just that personal profile. The helper checks its identity, 1.21.1 NeoForge loader, existing pins, enabled state and overlay lock. It stores backups in Ultimate Selection Extras and updates only Brine's checksum, pin and client file. The existing personal overlay scheduler can restore that pin after a CurseForge update. Original third-party archives and server files stay untouched.

The deployment helper snapshots the Windows speech, item and Codex scripts privately. Only the jar goes into client overrides. Local settings stay in the Brine checkout under `local/pack-voice`. An export on another PC requires a separately configured host. A pack with no matching host cannot execute repository operations. The voice host uses a foreground Java process and a fresh in-world session. A request to give items is checked again by the integrated server.

Run the Python tests for ecosystem, ecosystem exports, profile names, refresh_local_mods and ultimate_brine in the workspace. Verify one enabled jar by mod ID and SHA-512 after deployment. Use the normal release workflows for the four gameplay projects. Brine has no toolkit pin or Stonecutter checkout.

## Common workflows

From the installed workspace use the same commands as the gameplay mods.

    ./Feature.ps1 Start brine example
    ./Get-MinecraftStatus.ps1 -Offline -Mod brine
    python -B tools/workbench.py plan brine --scope Full
    python -B tools/workbench.py regress brine --branch feature/example --scope Full
    ./Invoke-MinecraftParity.ps1 -Checkout ../brine-worktrees/example -Scope Full

Use the normal track, workflow, queue, notes and metrics commands with the key brine. The main checkout lives at ../brine. Workbench discovers targets from pack-client/shared.gradle, checks the shared version contract and invokes the mod's own build script. A Full check runs the Node tests once, then verifies JUnit, package manifests, entry points and version metadata on eight targets. Iterate uses 26.3 Fabric. The queue pins revisions and caches verified jars. Client checks need a separate receipt. The context fixture in scripts/check-pack-context.py targets 1.21.1 NeoForge. Report other gameplay targets as unverified unless exercised.

Old feature receipts remain searchable. On an upgrade close Minecraft and stop the former World Studio profile and voice tasks before switching hosts. Preserve local/ and the per-user .brine journal. Install the renamed tasks after the published checkout is in place. Check the new host and profile receipts before retiring old tasks. The backup jars must stay outside mods folders.

## Connect a personal profile

The additional profile list lives in %USERPROFILE%\.brine\profiles.json. Keep it on this PC. It maps stable names to absolute launcher folders. Riverside uses the key riverside. Keep the ModrinthApp path through the profiles junction so the updater reads the correct app.db. The four built-in profiles keep their established paths and Ultimate keeps its separate overlay.

Run these examples from the installed workspace with the game closed. Registration opts this folder into brine client updates and local chat and speech processing. Each profile keeps its own voice settings. A pack cannot enroll itself.

    python -B tools/playtest/brine_profiles.py register riverside "$env:APPDATA\ModrinthApp\profiles\Riverside-0.1.1"
    python -B tools/playtest/brine_profiles.py list
    ./Sync-Brine.ps1

The normal two-minute task detects enrollment changes even when the published build stays the same. It checks the Modrinth installed content set or CurseForge instance metadata for game and loader, validates the jar and updates the listener after deployment. The registered-only route skips the Ultimate overlay. Full profile publication includes registered profiles. An unknown, missing or busy profile requires fixing the path or removing the entry. Run the following to disconnect a profile before moving or deleting it. This leaves the client jar, history and saves in place.

    python -B tools/playtest/brine_profiles.py remove riverside
    ./Sync-Brine.ps1

In a focused private singleplayer world wait for the greeting. Try /brine help and then close chat and hold F8 to ask where you are. Release to send. Check the matching host PID, client version and an actual reply. A simulated speech test does not establish microphone operation. For another PC distribute a matching client and companion with a local connection prompt. Never ship personal enrollment, account credentials or Workbench update permissions.

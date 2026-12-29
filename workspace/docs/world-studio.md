# World Studio deployment

World Studio ships a client companion to the personal test profiles. The registry key is `world-studio`. Its standalone 26.3 Fabric lab keeps the original menu, MCPFabric, world and authenticated local bridge. Use the [Studio player guide](https://github.com/jeremyepling/minecraft-world-studio/blob/main/docs/pack-voice.md) for controls.

## Publish a pack revision

1. On a Studio feature branch update `pack-client/version.txt` for shipped client changes. Run the Studio Node suite and guarded `scripts/Build-PackClient.ps1` for 1.21.1, 26.1.2, 26.3 and 26.4.1 with both loaders. Check the affected gameplay in private test worlds. The jar format is `worldstudio_menu-<minecraft>-<loader>-<version>.jar`.
2. Push the feature, integrate the verified revision into Studio main and verify the remote SHA. Keep local main on that revision with clean pack-client and script sources. A local change to the independent lab launcher Start-Chat.ps1 does not participate in pack deployment.
3. On first setup from the installed workspace run `./Sync-WorldStudio.ps1 -InstallTasks`. The current user's scheduled tasks check at login and every two minutes. One updates profiles when the published local Studio main changes. The other runs the voice listener using the installed snapshot. No automatic Git checkout, pull, merge or remote publication occurs.
4. Check `./Sync-WorldStudio.ps1 -Status` and the Studio checkout's ignored `local/pack-deploy/latest.log`. Match the installed revision and each destination checksum. If blocked close Minecraft and allow another check. For an immediate retry run `./Sync-WorldStudio.ps1 -Force`. Disable the two Minecraft World Studio tasks in Task Scheduler to suspend the service.

## Profile boundaries

`./Build-PlaytestMod.ps1 world-studio` updates 26.3 Fabric. `-AllProfiles` also updates 26.1.2 Fabric and NeoForge, the personal Create Ultimate Selection 2 client, and matching existing test exports. `-UltimateSelection` targets just that personal profile. The helper checks its identity, 1.21.1 NeoForge loader, existing pins, enabled state and overlay lock. It stores backups in Ultimate Selection Extras and updates only Studio's checksum, pin and client file. The existing personal overlay scheduler can restore that pin after a CurseForge update. Original third-party archives and server files stay untouched.

The deployment helper snapshots the Windows speech, item and Codex scripts privately. Only the jar goes into client overrides. Local settings stay in the Studio checkout under `local/pack-voice`. An export on another PC requires a separately configured host. A pack with no matching host cannot execute repository operations. The voice host uses a foreground Java process and a fresh in-world session. A request to give items is checked again by the integrated server.

Run the Python tests for ecosystem, ecosystem exports, profile names, refresh_local_mods and ultimate_studio in the workspace. Verify one enabled jar by mod ID and SHA-512 after deployment. Use the normal release workflows for the four gameplay projects. Studio has no toolkit pin or Stonecutter checkout.

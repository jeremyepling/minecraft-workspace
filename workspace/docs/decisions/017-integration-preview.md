# Integration Preview

[Workbench](../../ARCHITECTURE.md) owns the shared Modrinth instance for 1.21.1 NeoForge. The [registry](../../ecosystem.json) preserves the physical directory `1.21.1 NeoForge`. The launcher displays **Integration Preview**. [Feature Playtest](../dashboard.md#hand-off-a-gameplay-review) uses a dedicated instance for each enrolled branch and build. [Practice Worlds](016-practice-worlds.md) use separate main instances. Riverside keeps its own release and repair policy.

## Setup and operation

From the installed workspace, close the game and run the following commands. The one-time rename checks launcher identity and updates only generated display names. It keeps paths, IDs, launcher preferences, worlds and settings. If a managed instance is busy, scheduled upkeep retries the pending rename when idle.

```powershell
python -B tools/workbench_integration_preview.py --rename
./Enable-IntegrationPreview.ps1
python -B tools/workbench_integration_preview.py
```

The last command is a dry run. Use `--apply` to reconcile immediately or add `--mod hammer` to select one project. The limited per-user task runs at logon and every five minutes with a 20-minute limit and no overlapping runs. Successful primary Gradle handoffs wake it. The local report is `.workbench/integration-preview.json`. Use `./Enable-IntegrationPreview.ps1 -Disable` to pause it.

## Verified sources

- Hammer, Block & Brush, Frenchies and FloraFauna use clean main parity archives. Building Wands uses its guarded playtest project build and upstream release filename. Brine requires both main parity and the matching [published deployment](../brine.md) snapshot. Only Sync-Brine can install a new client before activating its matching host.
- Each checkout must match its registered path, repository, branch and local origin tracking revision. Upkeep does no fetching or pulling. Push or update the primary checkout through the normal development workflow. Each pass can request one missing verification through the offline queue. A failed, incomplete, superseded or active attempt prevents installation. Resolve failures through the original project check.
- A direct Gradle observation can explain a [dashboard comparison](../dashboard.md). Only checked archives may supply installed bytes. Use the verified feature handoff for a feature checkout. Generic installers and deferred workers reject shared preview writes.

## Safety and recovery

Keep one enabled jar per managed ID and the existing Cloth Config dependency. Recheck profile identity, activity, archive digest, destination and current receipt under the shared lock. Equal versions can contain different builds. Preserve the old file in `.playtest-builds` before a replacement. A busy profile, uncertain activity, missing or disabled jar, duplicate, changed input or locked file leaves the last working build available. The next pass selects current evidence again. No queued loose jar can authorize a retry.

Run the Full Workbench workflow including `test_integration_preview.py`, `test_profile_names.py` and `test_workbench_playtest.py`. Check the dry run, repeat the scheduled pass, and verify the isolated launch links after migrating the display names.

# Recover the mod marketing workflow

Keep the GitHub repositories, a private OneDrive library and access to both accounts. OneDrive sync can propagate deletions. Keep an independent offline copy of irreplaceable files before erasing a workstation.

## Before replacing a PC

In the installed workspace, use a new edition ID for every snapshot.

```powershell
python -B tools/workbench.py marketing backup hammer --edition before-upgrade-01
```

Repeat for each mod key. The command checks the recorded frames, draft media and client log hashes, then writes a ZIP and file index under `Minecraft Mod Media/<mod>/snapshots/<edition>` in personal OneDrive. It includes plans, captured takes and their logs, media drafts, production folders and standard review packets. Review inputs for sensitive content before backing them up. Keep the private library private. Verify sync completion separately from local readback.

Keep the recipe's pinned inputs under `<mod>/sources` using [marketing preserve](release-marketing.md#reusable-trailer-production). Keep curated private archives including historical pitches and editable originals under `<mod>/archive`. Standalone tools live under `workbench/tools-v1` in the library. The installer checks both against pinned SHA-256 values. Never run unverified programs from an archive.

## Restore to an empty folder

Install Git, PowerShell 7, Python 3.11 or later and JDK 25 including javac and jar on PATH. Reconnect personal OneDrive and make the library locally available. From the new Minecraft root, clone the repositories you use. Replace the library variable if restoring an offline copy. Supply the correct version of the configuration repository for historical tools.

```powershell
git clone https://github.com/jeremyepling/minecraft-workspace.git workspace-config
git clone https://github.com/jeremyepling/minecraft-toolkit.git minecraft-toolkit/main
git clone https://github.com/jeremyepling/hammer.git hammer/main
git clone https://github.com/jeremyepling/block-and-brush.git builders-workshop/main
git clone https://github.com/jeremyepling/florafauna.git florafauna/main
git clone https://github.com/jeremyepling/frenchies.git frenchies/main
$library = Join-Path $env:OneDriveConsumer 'Minecraft Mod Media'
$tools = Join-Path $library 'workbench/tools-v1'
./workspace-config/Install-MinecraftWorkspace.ps1 -InstallCodex -ReleaseTools $tools
./workspace-config/Install-MinecraftWorkspace.ps1 -Check -InstallCodex -ReleaseTools $tools
Set-Location workspace
python -B tools/workbench.py marketing restore hammer --edition before-upgrade-01 --library $library
python -B tools/workbench.py marketing takes hammer
python -B tools/workbench.py refresh
```

Use each mod's actual snapshot ID. Restore checks paths, hashes and collisions before copying. It rebuilds the local showcase draft index. A repeat skips identical files and rejects conflicting ones. Use a new folder for older snapshots. Reconnect archival footage to the original Git revisions when comparing releases. For a committed production use `marketing render <mod> --output <fresh-folder> --library <library-root>` and verify the approved digests. Historical edit projects and contact sheets stay in private archives.

## Check separately restored Workbench records

When the database and test archives have also been restored, [verify restored evidence](workbench.md#verify-restored-evidence) before scheduling replays. Check the relevant date range first if older logs predate recorded hashes.

## Scope

These steps restore the release tools and saved marketing work. They omit general Codex chat history, credentials, unrelated working trees, active queues, most test logs, the live Workbench database, cached build artifacts, third-party packs, local profiles and game worlds. Back those up separately if needed. Old packets provide historical context only. Rebuild release evidence on the restored workstation.

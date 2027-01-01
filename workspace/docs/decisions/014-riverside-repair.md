# Riverside repair after a Workbench install

Riverside owns the release manifest, private import and scheduled repair.
Workbench knows which file actually reached each profile. A build for a lab
or a different game version must never change the repair source for Riverside.

## Handoff

1. Riverside auto repair resolves its existing Modrinth profile and creates
   `%LOCALAPPDATA%\Riverside\workbench-v1\<scope>`. The scope is the first
   32 hex digits of SHA-256 over the filesystem-encoded, normalized absolute
   profile path (Python `os.fsencode(os.path.normcase(str(profile.resolve())))`).
   A read-only preview never enrolls a profile.
2. Workbench checks the exact 1.21.1 NeoForge target before installing a local
   mod into an enrolled profile. This leaves each mod's delivery policy intact.
   Brine has scheduled deployment. An ordinary lab build of a gameplay mod stays
   in the lab.
3. Under the shared profile lock, after installation, Workbench atomically
   replaces `<modId>.jar` in that directory with a verified copy, then publishes
   its usual `.playtest-builds/<modId>.sha512` receipt. A queued update counts
   only when the worker successfully installs it.
4. Riverside accepts only local mods in its manifest. It checks the receipt,
   identity, version and target, rechecks the plan under the same lock and
   restores missing files only while the profile is idle. A disagreement
   stops repair. Re-run the approved install to rebuild a damaged handoff.

The [Riverside repair guide](https://github.com/jeremyepling/riverside/blob/main/riverside/README.md#automatic-repair)
covers verification and release pins. The private import remains reproducible.
No Git commit, download or new pack export is needed for a routine repair update.

The [gameplay update watcher](015-riverside-updates.md) prepares new releases separately. It uses this same installation and repair handoff.

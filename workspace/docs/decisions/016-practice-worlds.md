# Local Practice Worlds

## Ownership

Workbench owns the [exercise catalog](../../worlds/practice.json), verification, scheduling and local launch receipts. The shared builder retains the legacy field-day ID, integration kits, tour adapter and combined archive rules. The four mod repositories continue to own gameplay and assertions. See the [architecture map](../../ARCHITECTURE.md), [station guide](../practice-stations.md) and [dashboard](../dashboard.md).

## Installation boundary

An explicit feature handoff or background preparation can enroll a clean passing artifact. Main must match the local published tracking ref. The production preview supplies only its loader version. Workbench registers a new local Modrinth instance for the branch, mod, artifact SHA-512 and loader combination. This keeps different same-version builds usable at once. It never repurposes a personal instance or changes a preview JAR. Registration on Windows uses one transaction to append one instance and one local content set, after checking the installed template, schema, uniqueness and ownership. It copies no credentials, launch settings, options, save or file records. A schema mismatch stops preparation. An unregistered folder left after interruption is preserved for inspection. Registration is a local launcher integration, so check it again after launcher updates.

A new save binds the build, revision, generator, station and exported datapack. Its world-level arrival latch grants the first empty inventory a hotbar once. Restore only a marked plot and depleted matching stock on reset. Save, transfer and rejoin do not trigger another grant. Retain existing archives and old saves. The Workbench check command dry-runs an opaque reference and repeats profile, mod, activity, save and lock validation. It does not open a game. A live launch holds validated file handles during Quick Play startup. Local verification and player sign-off are separate events.

## Pack boundary

Riverside owns its Creative yard, exporter and the content of workbench-practice.json. Workbench looks up the unique installed Riverside instance, checks its 1.21.1 NeoForge 21.1.268 content set and verifies all enabled file pins from the exact published pack.json. The save folder under saves uses Workbench-riverside- followed by the first twelve lowercase hex characters of the raw manifest SHA-256. Schema 1 records the full hash, game, loader, mod, name and station list. A marker cannot supply a path or command. Only background preparation may invoke the tracked exporter from a clean published tree with matching Full evidence. Missing or mismatched packs stay blocked. Third-party packs have no automatic updater or launch mapping here.

## Verification

Run the Full project workflow, including isolated Python and DOM checks. Check cold and warm preparation, same-version rebuilds, stale receipts, changed files, profile locks, hosted filtering, the [protected interaction fixture](../practice-stations.md) and every installed Launch link. A passing baseline only establishes generation and station readback for its pinned inputs.

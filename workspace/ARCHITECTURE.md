# Minecraft project map

Use the [project map and parallel commands](docs/workbench-pilot.md) to distinguish standalone parity, Brine, Riverside, Quest Atlas, Modpack Toolkit, Minecraft Toolkit and Wands. The [project check decision](docs/decisions/012-project-checks.md) defines the evidence boundaries.

The [Workbench scheduler](docs/decisions/007-workbench-scheduler.md) coordinates local checkouts and available memory. [Pack tests](docs/workbench.md#modpack-memory) use reviewed client and server heap budgets for the exact export.

[Integration checks](docs/decisions/009-integration-checks.md) run through Workbench across both loaders. The owning mods select official provider runtimes and supply the gameplay assertions. See [the matrix](docs/workbench.md#integration-checks).

The [release report](docs/release-readiness.md) joins [dependency findings](docs/dependency-watch.md), [scheduled checks](docs/regression-watch.md), committed [player-facing materials](docs/release-marketing.md) and existing evidence for the four standalone mods. The [execution boundary](docs/decisions/008-release-evidence.md) keeps remote lookups and local test execution separate from read-only reports and publication.

[Maintenance](docs/workbench.md#maintenance) ranks gaps on clean primary revisions. [Visual and performance references](docs/workbench.md#regression-baselines) are local decisions with explicit replacement history. Guarded runners record the evidence. The dashboard and MCP expose recommendations without running them. [Two-player adapters](docs/two-player.md) are compiled only for disposable 26.3 Fabric servers. The mod jars and closed worlds remain unmodified.

[Generated actions](docs/workbench.md#sequence-exploration) compare production Java logic with independent expectations. Each adapter identifies the source files it compiles and the limits of its checks. [Two-player GameTests](docs/workbench.md#two-player-gametests) exercise server interactions separately, with a named selector and a fresh XML report from the owning mod.

[Workbench persistence checks](docs/workbench.md#save-and-multiplayer-checks) use an immutable 26.3 Fabric jar from a queued build or verified direct Full run for each standalone station. Only the selected mod and Fabric API enter that private server. The first process seeds state and the second observes it. Frenchies owns a separate two-player fixture on 1.21.1 NeoForge. Coverage compares recorded evidence with the primary checkout's revision.

Workbench stores [handoffs and engineering notes](docs/workbench.md#feature-handoffs) in the local history database shared by Minecraft chats on this PC. The CLI records work. Codex reads through MCP and assigns people or agents. The existing checkout locks and release owners retain execution and publishing authority. [Evidence adapters](docs/workbench.md#save-and-multiplayer-checks) validate server receipts and compare captures without modifying production jars or baseline worlds.

[Workbench](docs/workbench.md) indexes feature decisions, parity runs and saved evidence locally. Its [scheduler](docs/decisions/007-workbench-scheduler.md) dispatches independent checks through the existing locks. The owning test runners still decide whether a check passed.

[Integration Preview](docs/decisions/017-integration-preview.md) keeps the shared 1.21.1 NeoForge profile on verified primary builds. Feature Playtest uses separate instances.

Use [Practice Worlds](docs/test-worlds.md) to generate independent worlds. [Local enrollment](docs/decisions/016-practice-worlds.md) isolates main builds, gameplay reviews and the Riverside pack. The recipe separates the loaded mods from the selected test areas. [Triage and planning](docs/workbench.md#failure-triage) associate reviewed comparisons with archived failures and suggest checks without dispatching them.

Start with [ecosystem.json](ecosystem.json). Each project declares a purpose, repository, working branch, relative checkout and packaging policy. Each contract names participants, an observable result and a repeatable scenario. Target versions live in each checkout. A toolkit consumer’s module selection, namespace and revision come from its pinned properties. Never copy a list of current SHAs into this guide.

| Owner | Where to start |
| --- | --- |
| [Hammer](https://github.com/jeremyepling/hammer/blob/main/ARCHITECTURE.md) | Survival mining, traversal, enchantments, stages and thrown tools |
| [Block & Brush](https://github.com/jeremyepling/block-and-brush/blob/main/ARCHITECTURE.md) | Construction, structural memory, previews, material exchange and history |
| [FloraFauna](https://github.com/jeremyepling/florafauna/blob/main/ARCHITECTURE.md) | Progression, automation, recovery and the combined development launcher |
| [Frenchies](https://github.com/jeremyepling/frenchies/blob/main/ARCHITECTURE.md) | Ownership, behavior, equipment, travel and deliveries |
| [Toolkit](https://github.com/jeremyepling/minecraft-toolkit/blob/main/ARCHITECTURE.md) | Pure Java modules, relocation and pinning |
| [Wands](https://github.com/jeremyepling/wands/tree/playtest) | Upstream-compatible fork and integrated testing branch |
| Workspace | Coordination, test evidence, release checks and profile delivery |

Block & Brush uses the tagline “An artisan’s toolkit for Minecraft”. Its GitHub repository is `block-and-brush`. The local folder and Workbench key stay `builders-workshop` to preserve worktrees and check history. Use the mod ID `block_and_brush` for every loader, recipe, resource and companion. This pre-release namespace change has no save migration.

## [Version parity](docs/decisions/006-version-parity.md)

The four standalone mods share gameplay, controls and regression cases across all supported versions and both loaders. Integrate on 1.21.1 NeoForge, then verify every declared target with [Invoke-MinecraftParity](Invoke-MinecraftParity.ps1). Each mod owns its API adapters. The profile installed for manual testing is independent of the support matrix.

## Shared versioning

The four standalone mods listed with `kind: mod` in the registry pin the [main patch action](tools/versioning/action.yml). GitHub updates the mod version on main. The local installer reads that version from the built jar. See [main builds and exports](docs/release-management.md) for the handoff.

## Choosing a change

Use Get-MinecraftRelationships for a project and Get-MinecraftImpact for a mod or toolkit module. Inspect the current branch with Get-MinecraftStatus. Read the owning architecture, integrations and testing notes. The registry identifies participants. Each implementation defines its own behavior.

- [Relationships and expected behavior](docs/relationships.md)
- [Shared code](docs/shared-code.md)
- [Compatibility](docs/compatibility.md)
- [Testing and health](docs/testing.md)
- [Release management](docs/release-management.md)
- [Decisions](docs/decisions/001-independent-mods.md)

The registry applies to this mod family and the Wands testing fork. Other upstream forks remain independent. No runtime discovery service or workspace install is required to play.

[Trailer production](docs/release-marketing.md#reusable-trailer-production) reads each standalone mod's committed text recipe. Workbench owns editing tools and local drafts. The private library stores named inputs and archive snapshots. [Production boundaries](docs/decisions/010-trailer-production.md) keep private files separate from the public ZIP.

## brine

The [Brine profile handoff](docs/brine.md) links a versioned client-only pack jar with private local scripts for each published main revision. The shared [Riverside promotion](docs/decisions/015-riverside-updates.md) controls all five local pins. Other enrolled packs advance with verified main. A single listener selects the matching Windows scripts by client hash. The [ownership decision](docs/decisions/011-brine.md) keeps pack distribution separate from the dedicated creative lab.

## Personal projects and deployment

The [Riverside update watcher](docs/decisions/015-riverside-updates.md) checks published gameplay versions on a successful main build notification and on a schedule. Workbench checks each published build against its 1.21.1 NeoForge receipt, then verifies all ready updates in one pack. Later builds enter the next batch. Failed Survival trials use the installed baseline for comparison. Each mod retains its own retry history and delivery status. An agent verifies the private pack before Workbench updates the idle profile. Riverside owns release pins, the private import and missing-file repair.

The [Riverside campaign](https://github.com/jeremyepling/riverside/tree/main/riverside/campaign) is the source for the FTB book, Brine knowledge and guide. [Modpack Toolkit](https://github.com/jeremyepling/modpack-toolkit) owns the [campaign contract](docs/decisions/013-campaign-contract.md), compiler, prerequisite, material and recipe checks, stateless analysis and pack utilities. [Quest Atlas](https://github.com/jeremyepling/quest-atlas) owns reusable guide components, conversation context, local project memory and the desktop relay. Brine owns the game adapter. FTB validates progress and rewards. Workbench uses the Riverside toolchain pins for [isolated checks](docs/workbench-pilot.md#pack-development).

Workbench tracks Brine and the Riverside Modrinth pack separately. Riverside owns pack pins, repairs and private imports. Brine owns its client and voice host. Workbench owns the [Windows session probe and deployment scheduler](docs/decisions/007-workbench-scheduler.md). Both profile writers take the same lock and revalidate before installing. [The repair handoff](docs/decisions/014-riverside-repair.md) keeps local mod recovery aligned with Workbench installations. Tracking Riverside creates no standalone build or release targets.

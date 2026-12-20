# 005 Rebuild playtest worlds per target

A saved region can contain provider blocks, entity data and version-specific registries. Sharing one mutable save would carry player changes across scenarios and make loader changes risky. Store a single [layout and dependency matrix](../../worlds/field-day.json) with the workspace runner. Resolve it against the dedicated runtime's mod metadata and create a closed baseline per game, loader and set of providers.

The workspace owns the server lifecycle, archive format, basic kits and disposable copy operation. Frenchies owns its [specialized stations](https://github.com/jeremyepling/frenchies/tree/main/scripts/field_day) and validates its own saved behavior. Consumers can run independently. A missing optional provider removes its stations. An unsupported Create combination fails before generation.

Separate the loaded mods from the selected test areas. Loading a companion to reproduce an interaction does not imply that its fixtures belong in the world. Generate standalone worlds by default and select the smallest set of stations explicitly for integrations. Record both sets in the archive with the jar digests. Older archives contain areas for all their first-party mods.

Follow the [workflow](../test-worlds.md) to rebuild when a dependency or station changes. The extra server startup buys a real check of command syntax and registered blocks and items. Preserve focused GameTests for cases needing precise initial state.

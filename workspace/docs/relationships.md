# Relationships

Run `./Get-MinecraftRelationships.ps1 -Mod hammer` from the installed workspace. The response includes ownership, targets, selected toolkit modules, pin and scenario contracts. Use `./Get-MinecraftImpact.ps1 -Module radial` to separate direct consumers from test partners. Shared scenarios can involve extra mods without turning them into dependencies.

| Relationship | Producer and consumer | Signal |
| --- | --- | --- |
| Optional diagnostics | Hammer supplies the stack formatter to FloraFauna | Fabric ObjectShare `hammer:tool_diagnostics` or NeoForge IMC `hammer_tool_diagnostics`. Confirm locked details stay hidden. |
| Companion reload | FloraFauna hosts all four standalone mods | The named Mallet, named Hammer, symbiote and same owned Frenchie survive reload. |
| Shared input | Hammer and Block & Brush independently interpret C | Switching tools never opens both wheels or changes the previous item. |
| Building controls | Block & Brush alongside Wands in the five-mod profile | Switching the held item must discard old C and J actions. |
| World edits | Block & Brush snapshots may be changed externally | Reject a stale apply before spending materials. The original actor owns the external edit. |

Use the [decision records](decisions/001-independent-mods.md) when proposing a new boundary. When adding a mod, add its registry row and contracts, its own guides and loader registrations, and a scenario with presence and absence checks. Update the FloraFauna settings companion list for standalone participants. Test both export and installed paths.

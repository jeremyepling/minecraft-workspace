# Field Day test worlds

Frenchies, Hammer, Builder's Workshop and FloraFauna share [one recipe](../worlds/field-day.json). Commit the recipe, datapack sources and tests. Keep generated worlds, runtime jars and session data local. The recipe is workspace JSON schema version 1. Minecraft runs ordinary datapack functions and saves a native world for each target.

See [the design decision](decisions/005-test-worlds.md) for ownership.

## Choose the runtime

Use Python 3.11+ and a configured dedicated server with an accepted EULA, libraries and the server-compatible versions of the mods under test. Fabric requires fabric-server-launch.jar and server.jar. NeoForge uses the args file in the specified loader's libraries. See the recipe for pins. Use the actual client and server mod IDs and versions when checking compatibility.

| Game | Java | NeoForge Create station when installed | Fabric |
| --- | --- | --- | --- |
| 1.21.1 | 21 | Official Create, hand crank and manual depot | No Create |
| 26.1.2 and 26.3 | 25 | Create Adapted with create_original assets, wheel and hauling | No Create |
| 26.4 and 26.4.1 | 25 | No Create | No Create |

This matrix describes the adapters implemented here. Only claim gameplay coverage for a combination actually run. Without Create the workshop is omitted. Waystones needs Balm and Sophisticated Backpacks needs Sophisticated Core. Farmer's Delight is optional. The loader validates actual jar compatibility. The runner checks IDs, duplicate mods and station contents. Check logs for loaded providers and compare world-recipe.json inside the archive with the intended client before use.

## Build and run

From the installed workspace, choose an unused archive name. The examples use local runtimes on Jeremy's PC. Replace the paths elsewhere. Pass --java with the correct Java executable when needed and --frenchies with a feature checkout when testing new stations.

```powershell
$root = "$PWD/manual-playtests/frenchies-field-day"
python -B tools/playtest/field_day.py "$root/server" "$root/next.zip" --minecraft 1.21.1 --loader neoforge
python -B tools/playtest/world_recipe.py "$root/next.zip" "$root/session-01" --minecraft 1.21.1 --loader neoforge
python -B tools/playtest/field_day.py "$root/fabric" "$root/next-fabric.zip" --minecraft 26.3 --loader fabric
```

Each build uses a private loopback server. Its printed directory retains the logs and copied runtime for diagnosis. The server performs station checks, saves and stops before export. Preserve the last verified baseline until the replacement passes. Give each client its own copy under its saves directory or pass the extracted directory as the scripted client's source. Never upgrade a baseline in place or reuse a player's live world. The copy tool rejects a different game version, loader or existing destination. Rebuild when providers, recipe or fixtures change. Keep isolated GameTests for controlled cases.

On this PC the 1.21.1 baseline is Base-1.21.1.zip in the directory above. After closing the client, run New-FieldDay.ps1 there for a fresh manual session. Launch-FieldDay.ps1 resumes the original session. The four-mod Fabric baseline is Base-26.3-fabric.zip.

## Extend the layout

Add basic tool and supply barrels under kits with a mod ID, title, x coordinate and item stacks. The runner checks every slot. Without Frenchies only the matching kits are built. Frenchies adds the tour through its scripts/field_day/build_world.py adapter. Keep its signs, terrain, commands and checks together in that checkout. For new targets update the matrix, the adapter and tests together. Verify both presence and absence of optional providers, then build on the target and record the revision, loaded jars and station results.

Run `python -B -m unittest discover -s tests -p test_field_day.py` here and `python -B -m unittest scripts.field_day.test_pack` in Frenchies.

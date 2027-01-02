# Practice Worlds

Use **Launch** for a mod's prepared main build. A feature's **Playtest** opens its own review copy. Follow the stone path between the glowing numbered boards. The left barrel contains a spare kit and supplies. Take an empty hotbar slot along for interactions that need an empty hand. Read across the two pairs of signs for actions A and B, their outcomes and a retry.

| World | First tool or item | Exercises in path order |
| --- | --- | --- |
| Hammer Proving Grounds | Forged Hammer | Quarry, Ore strike, Gap crossing, Forge, Summit |
| Block & Brush Workshop | Paintbrush | Paint studio, Roof bench, Copy window, Meadow, Undo yard, Viewfinder |
| Frenchies Training Grounds | Frenchie spawn egg | Kennel, Fetch lane, Mail room, Agility, Copilot |
| FloraFauna Gardens | Resonant Bloom | First bloom, Root beds, Item intake, Barrier pens, Mining pods, Dash landing, Husk recovery, Mob transport, Iron garden, Creeper pen, Blaze pen, Enderman pen |

Each new standalone save starts in Creative. The first player with an empty inventory receives the chosen station's kit on first login. An existing inventory stays intact and closes the same one-time grant. Returning to a save keeps the player's position, selection and remaining items. Use the barrel for replacements. A review can start at another exercise. In Frenchies, the path south from the kennel leads to the original agility course and tour.

**Reset Station** is the stone button under the rightmost sign. Move outside the colored rim, collect loose items, lead animals out and remove vehicles, containers and machines. Leave the labeled barrel's original stacks in their assigned slots or take them out. Press once. Green feedback confirms the marked plot and stock were rebuilt. Yellow feedback explains what needs clearing before retrying. The plot is disposable. Store personal builds and possessions elsewhere. Reset leaves other stations, inventories, pets, progression, tool history and the older tour alone. For first-contact hints or another fresh start, use a new copy.

The [target matrix and integration kits](../worlds/field-day.json) and [standalone exercises](../worlds/practice.json) are versioned together. The historical `field-day` identifier, folder names, adapter and archive format remain available. Keep generated worlds, runtime jars and session data local. Minecraft runs ordinary datapack functions and saves a native world for each target.

## FloraFauna Gardens

Open **Workbench → Practice Worlds → FloraFauna Gardens → Launch**. The source is `workspace/worlds/practice.json` in the Workbench configuration checkout. Workbench uses the shared builder and a verified FloraFauna main JAR to generate the save. A recipe update prepares a fresh save for the existing launch entry and preserves earlier saves. The station signs cover the short trials. Use these steps for the longer checks.

- **Barrier pens.** Use the held barrier's configuration (default **B**) to select cows. Place a row on the wool and close the pen's corners so animals cannot walk around it. Lure a cow with wheat, compare it with a gecko, and walk through yourself. Hold a barrier to see the outline and switch away to check that it disappears. Sneak-use a blank barrier on the placed block to copy its configuration. In Survival, crouch and mine the placed block with a pickaxe. Inspect both items for the cow filter. Repeat with the zombie or iron golem from the barrel as a second filter.
- **Mining pods.** In Survival, put the hardened anchor beside one three-stone row and mine all three blocks. Check the resulting pod with an empty hand, save and quit, then reopen the same save. Break and collect the pod, place it over a hopper feeding an empty chest, and verify exactly three cobblestones reach the chest. The old anchor should hold none. Use the other stone row and the feral anchor to check that breaking a feral pod spills its stock. For a detached-pod control, put the packed hardened pod over a hopper away from either anchor before checking the count.
- **Husk recovery.** Use a fresh save for the first bond. Stow your existing gear. Eat pollen, place the Cocoon Chamber on gold, bind and set your spawn there. Wear the boots, hold three copper ingots in your offhand, and note the slot with 17 amethyst shards. In Survival with Keep Inventory off, use `/kill` at the red end of the runway. Respawn, quit, reopen the same save, follow the waypoint and use the husk. Check the counts, armor and offhand slots. Use the spot again and check that it grants nothing further.
- **Husk ownership and capacity.** Use a fresh copy for a two-player trial. Die with just the 17 shards. Have the second player use the husk and try to mine it. Check that it stays and the second player gets zero. As the owner, fill 35 inventory slots with one cobblestone each and hold 64 shards in the last slot. Use the husk and check that 64 remains 64. Stow one shard, try again and check that the stack returns to 64 with 16 still in the husk. Disconnect and rejoin while the other player stays. Clear one cobblestone slot, then interact twice. The owner should end with 80 shards, the chest with one, and the other player with zero. The husk should be gone.
- **Mob transport.** Put the input on copper and the output on the near gold marker. With an empty hand, crouch-use the input, then use the output. Spawn and bond one cow by the input. Check that the output releases exactly one cow and its bond survives. For the longer route, move the output to the far marker or farther along the flat ground, within loaded range. Run a new cow through. Unlink by crouch-using the input just after capture, before arrival. Confirm the input holds one cow, quit and reopen the same save, and relink to the original output. Check that the same bonded cow emerges once. Keep the exit clear and remove the previous cow before trying again.
- **Iron garden.** In Creative, spawn an iron golem on the bare soil, use a Mob Symbiote on it and put an empty chest on gold. Watch it plant poppies, convert them to ferric poppies, harvest and deposit them. Hit it once with an empty hand and watch gardening stop. Stay nearby and leave it unharmed for five minutes at default settings, then check that work resumes.
- **Fear pens.** Use Creative and bond each test mob before adding its trigger. In Creeper pen, place the creeper on green and tame and sit the cat on orange where the creeper can see it. Expect panic, gunpowder and a living creeper. In Blaze pen, place two snow blocks nearby and check for blaze rods and a living blaze. Remove the snow, wait out cooldown and try a snow golem alone. In Enderman pen, put polished diorite at eye height and within sight. Check for an ender pearl and a living enderman. Remove the diorite, wait out cooldown and try an armor stand wearing a carved pumpkin. For a calm control, clear all triggers and wait out the cooldown before repeating. Move the mobs out before resetting any pen.

See [the design decision](decisions/005-test-worlds.md) for ownership.

Use **one disposable world per scenario**. The shared part is the generator, dependency matrix and checks. Frenchies owns the dog tour and its specialized stations. Each other mod has its own independent practice area. Only build a combined layout for a particular interaction. Keep the existing archives intact.

## Choose the runtime

Use Python 3.11+ and a configured dedicated server with an accepted EULA, libraries and the server-compatible versions of the mods under test. Fabric requires fabric-server-launch.jar and server.jar. NeoForge uses the args file in the specified loader's libraries. See the recipe for pins. Use the actual client and server mod IDs and versions when checking compatibility.

| Game | Java | NeoForge Create station when installed | Fabric |
| --- | --- | --- | --- |
| 1.21.1 | 21 | Official Create, exercise wheel, cargo route and train | No Create |
| 26.1.2 and 26.3 | 25 | No Create | No Create |
| 26.4.1 | 25 | No Create | No Create |

This matrix describes the adapters implemented here. Only claim gameplay coverage for a combination actually run. Without Create the workshop is omitted. Waystones needs Balm and Sophisticated Backpacks needs Sophisticated Core. Farmer's Delight is optional. The loader validates actual jar compatibility. The runner checks IDs, duplicate mods and station contents. Check logs for loaded providers and compare world-recipe.json inside the archive with the intended client before use.

## Check standalone fixtures before testing

Run the read-only inventory from the installed workspace. Select only the
mod and target needed for the current check. Omit both to list all standalone
targets. A clean, passing parity queue ID selects that exact build, including
a feature branch. Without it, the inventory looks for the latest attempt at
the clean main revision for each target.

```powershell
python -B tools/workbench_fixtures.py --mod builders-workshop --target 1.21.1-neoforge
python -B tools/workbench_fixtures.py --source $job --target 1.21.1-neoforge --strict
```

The inventory never launches Java, writes to history, extracts an archive
or modifies an existing world. Use `--strict` for a required target. It exits
with an error unless every selected fixture is ready.

| Result | Meaning and next action |
| --- | --- |
| READY | The closed standalone archive matches the recipe and pinned build for preparation. Check what actually loads in the gameplay log. |
| UNVERIFIED | The archive can be inspected but the exact build is missing. Supply a passing parity job. |
| MISSING | No matching archive exists. Build just the requested baseline. |
| STALE | Compare the reported loader, providers, stations, kit layout or JAR hashes. Generate a new world alongside the old one. |
| INVALID | Inspect the input or digest failure first. Keep suspect files for diagnosis. |

For 26.3 Fabric the configured dedicated template supplies the actual loader
and Fabric API digest. The inventory and `queue prepare` prefer a verified
persistence or benchmark cache entry keyed by the runtime, JARs, generator,
recipe and applicable Frenchies adapter. They check its SHA-512 sidecar.
Other targets use the recipe loader pin and check recorded JAR hashes against
the selected mod artifact. Confirm the client API and other runtime files
independently. A cache match or prepared save provides no gameplay verdict.

For a missing 26.3 Fabric fixture for Block & Brush, Hammer or FloraFauna,
use `./Invoke-WorkbenchPersistence.ps1 -SourceId $job` on a passing clean
parity job. This guarded headless check can create the private baseline and
verify a restart. It leaves the manual archives and runtime untouched.
For other targets follow the matching runtime instructions below. Preserve
the original save. A legacy `builders_workshop` world, a combined archive
or a world with extra providers cannot fill a standalone slot. Keep
integration worlds in the [combined workflow](#standalone-and-combined-saves).

## Build and run

From the installed workspace, choose an unused archive name. The examples use local runtimes on Jeremy's PC. Replace the paths elsewhere. Pass --java with the correct Java executable when needed and --frenchies with a feature checkout when testing new stations.

```powershell
$root = "$PWD/manual-playtests/frenchies-field-day"
./Invoke-MinecraftCheck.ps1 -Kind Headless -MinecraftVersion 1.21.1 -Checkout $PWD.Path -Run {
    python -B tools/playtest/field_day.py "$root/server" "$root/next.zip" --minecraft 1.21.1 --loader neoforge --mods frenchies --exercise post
}
python -B tools/playtest/world_recipe.py "$root/next.zip" "$root/session-01" --minecraft 1.21.1 --loader neoforge
./Invoke-MinecraftCheck.ps1 -Kind Headless -MinecraftVersion 26.3 -Checkout $PWD.Path -Run {
    python -B tools/playtest/field_day.py "$root/fabric" "$root/next-fabric.zip" --minecraft 26.3 --loader fabric --mods frenchies
}
```

Each build uses a private loopback server. Its printed directory retains the logs and copied runtime for diagnosis. The server performs station checks, saves and stops before export. Preserve the last verified baseline until the replacement passes. Give each client its own copy under its saves directory or pass the extracted directory as the scripted client's source. Never upgrade a baseline in place or reuse a player's live world. The copy tool rejects a different game version, loader or existing destination. Rebuild when providers, recipe or fixtures change. Keep isolated GameTests for controlled cases.

On this PC the 1.21.1 baseline is Base-1.21.1.zip in the directory above. After closing the client, run New-FieldDay.ps1 there for a fresh manual session. Launch-FieldDay.ps1 resumes the original session.

### Build for a Workbench review

For a gameplay review use [the Workbench handoff](dashboard.md#hand-off-a-gameplay-review). Supply a closed archive built with the exact parity artifact and installed NeoForge patch, or pass `--runtime` with a configured server for that patch. The template needs its NeoForge launch arguments and libraries, an accepted EULA and a `mods` directory containing just the selected first-party mod. Its jar can be an older build. The protected headless runner replaces it with the pinned jar in a private server copy and verifies the station before exporting a new archive under `.workbench/playtest-worlds`. Existing runtimes, archives and saves remain available.

## Standalone and combined saves

For automatic selection, name the archive `Base-<game>-<loader>-<sorted IDs>.zip`, joining IDs with +. Keep it in manual-playtests/frenchies-field-day. That directory name is historical. Keep previous exports until the new baseline passes. Use a new output path if a file already exists.

```powershell
./Invoke-MinecraftCheck.ps1 -Kind Headless -MinecraftVersion 26.3 -Checkout $PWD.Path -Run {
    python -B tools/playtest/field_day.py "$root/fabric" "$root/Base-26.3-fabric-hammer.zip" --minecraft 26.3 --loader fabric --mods hammer
}
./Resolve-FieldDay.ps1 -Target 26.3 -Loader fabric -Mods hammer -Destination "$root/hammer-session"
```

The build flag --mods filters only first-party jars in the private runtime. Use a clean runtime containing only the requested providers. The resolver checks the exact mod IDs except Fabric API before extraction. It returns no path for a missing automatic baseline and refuses a mismatched archive. Existing explicit closed folders remain available for custom setups.

With multiple first-party jars the shared builder requires explicit `--stations`. The Frenchies profile selects its own tour. For a compatibility check that needs Frenchies loaded alongside Hammer, keep only the Hammer area and use a distinct archive suffix. Specify sorted station IDs after `-stations-` in the filename.

```powershell
$archive = "$root/Base-26.3-fabric-frenchies+hammer-stations-hammer.zip"
./Invoke-MinecraftCheck.ps1 -Kind Headless -MinecraftVersion 26.3 -Checkout $PWD.Path -Run {
    python -B tools/playtest/field_day.py "$root/fabric" $archive --minecraft 26.3 --loader fabric --mods hammer frenchies --stations hammer
}
./Resolve-FieldDay.ps1 -Target 26.3 -Loader fabric -Mods hammer,frenchies -Stations hammer -Destination "$root/hammer-integration"
```

Compare the recorded mod IDs, providers, loader version, station IDs, checks, seed and jar SHA-512 digests against the intended configuration. Rebuild for each target and record the source revisions with the run. Older archives omit hashes and assume one area for each first-party mod. Without `-Stations` the resolver expects all explicitly requested first-party IDs to have areas. A caller-supplied closed directory bypasses archive validation, so verify it independently.

Use [Hammer](https://github.com/jeremyepling/hammer/blob/main/docs/testing.md) and [FloraFauna](https://github.com/jeremyepling/florafauna/blob/main/docs/testing.md) with -Target 26.3 -Loader fabric -PrepareOnly to check disposable scenario copies. Use [Block & Brush](https://github.com/jeremyepling/block-and-brush/blob/main/docs/testing.md) for manual copies. Its Brush Studio cases still control their own initial state. [Frenchies](https://github.com/jeremyepling/frenchies/blob/main/scripts/field_day/README.md) also supports its pinned NeoForge setup with companion jars.

Official Create works directly in the 1.21.1 yard. With Frenchies installed, use the whistle on the wheel and follow the wrench signs to set up a cargo route. Waystones and Farmer's Delight supplies follow the installed mods on either loader. Dog backpack supplies require NeoForge and Sophisticated Backpacks with Core. The builder verifies the approved official jar by SHA-512 and excludes Create on other targets. Each third-party add-on must match its own Minecraft version, loader and Create API.

## Extend the layout

Follow the [station authoring and verification guide](practice-stations.md) to turn an uncovered feature into an exercise. Keep legacy integration barrels under `kits`. Frenchies adds the tour through its `scripts/field_day/build_world.py` adapter. Keep the tour's signs, terrain, commands and checks together in that checkout. For new targets update the matrix, the adapter and tests together. Verify both presence and absence of optional providers, then build on the target and record the revision, loaded jars and station results.

Run `python -B -m unittest discover -s tests -p 'test_field_day*.py'` here and `python -B -m unittest scripts.field_day.test_pack` in Frenchies when the tour changes.

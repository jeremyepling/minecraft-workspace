# Author a Practice Worlds station

Start from a concrete player question. For example, can a player who aimed at ore and released the wheel still switch back to a single block after rejoining? Choose one success and one variation that could reveal a false pass. Read the mod's current player guide, the closest named regression and the first failing observation. Check the registry IDs in the mod source. Display names can differ from registry names.

## From a plan to a station

From the installed workspace, inspect the plan and draft a station for a tracked feature. Replace the example branch with the exact branch from the plan.

```powershell
python -B tools/workbench_practice.py plan
python -B tools/workbench_practice.py draft hammer feature/example
```

A draft is a starting point. Replace copied equipment, plots, risk labels and retry text. Shorten the player's instructions to fit the signs. Append the reviewed station in the source checkout's [practice.json](../worlds/practice.json), under `worlds.<mod ID>.stations`. For Block & Brush the tracker key is `builders-workshop` and the mod ID is `block_and_brush`. Keep the default station first. Keep the older mod selection, target pins and integration kits in [field-day.json](../worlds/field-day.json).

| Field | Meaning |
| --- | --- |
| `id` | Stable lowercase exercise selector of at most 31 letters, digits, underscores or hyphens, starting with a letter. |
| `title` | Plain English title. Use at most 13 characters so the neighboring direction signs have room. |
| `origin` | Board center. Use X = 20 times the zero-based station index and Y = 64. Use Z = −8 or −80 for Frenchies. Keep 2 to 12 stations per lane. |
| `keywords` | Distinct player terms, control names and test names used to associate asks with stations. |
| `risks` | Choose from `irreversible`, `persistence`, `multiplayer`, `interaction`. Include a reason to try the risky path in the variants. |
| `kit` | Ordered hotbar, one to nine item stacks. Slot zero is the held tool. Leave an empty slot for empty-hand interactions. |
| `supplies` | Additional barrel items after the kit. Use at most 26 total stacks. Reserve slot 26 for the custody check. |
| `plots` | Ordered fills. Each `block` is a namespaced registry ID and `bounds` is `[x1,y1,z1,x2,y2,z2]`, inclusive. X and Z are offsets from the board, Y is absolute. |
| `variants` | Exactly two objects with `action` and `expect`. Each value wraps into three lines of 15 ASCII characters beneath a heading. Say which input commits the action and how to recognize success. |
| `retry` | Three more lines for recovery, an alternative setup or a reminder to use a fresh copy for one-time progression. |

Use item strings such as `hammer:hammer` and `minecraft:torch 32`. Use vanilla or this mod's IDs. Check each maximum stack size in the target game. Do not put commands or arbitrary NBT into the catalog. The mod's optional provider adapter owns provider-dependent placements.

## The marked plot

Facing the signs, walk through the middle opening. The reset area is inside the colored rim, X −5 through +5 and Z −11 through −3, from Y 63 through 70. Keep the board, walkway and a clear layer above the plot outside the fills. The builder starts with grass at Y 63 and air above it. Keep the entrance cell at offset (0, 63, −3) grass for the reset test. Use plain blocks for the fixture. Let the player place machines or pets with items from the barrel so the mod establishes real ownership. Put linked storage, vehicles and living companions outside the plot before resetting it.

The button at (+4, 64, +1) powers the command block on the board. Before touching the plot it checks loaded chunks, intersecting entities, the labeled barrel at (−4, 64, 0), stored stack data, possible extraction below the barrel, block entities in all 792 plot cells and overhead clearance. A named or filled stack in a stock slot must stop the reset even if its item ID is correct. A missing stack or a smaller plain stack in its original slot is valid. Successful resets replace only the plot and dedicated stock. The player keeps any supplies they already took. A blocked reset explains what to move. No reset grants the hotbar or rewinds a mod's progression, memory, mail or ownership records.

For fresh initialization the hidden `practice:welcome` advancement runs once on the first player tick. A latch in `practice:arrival` closes the grant for this save even when a nonempty inventory prevents initial provisioning. No load-time refill runs. A new copy of the unclaimed archive is the recovery control. Keep the same player and same extracted world across a rejoin check.

## Verification

Run the focused tests from the source checkout's workspace directory.

```powershell
python -B -m unittest discover -s tests -p 'test_field_day*.py'
```

Build through the [protected launcher](test-worlds.md#build-and-run), choosing a fresh archive and a matching game, loader and installed mod. Use `--mods hammer --exercise veins` to start at Ore strike, for example. Leave `--exercise` off for the default. `--stations` still selects mod areas for explicit integrations. The builder presses every button on the private server after changing the entrance and depleting a slot. It reads the signs, restored floor, plots, stock counts and unclaimed latch before saving. This establishes fixture readiness.

For an interaction check, set `$runtime` to a matching 1.21.1 NeoForge server, `$archive` to the trusted freshly generated ZIP and `$jar` to the exact built JAR or matching immutable artifact. Use absolute paths. From the installed workspace run the following.

```powershell
$probe = Join-Path $PWD 'tools/playtest/practice_probe/run.py'
./Invoke-MinecraftCheck.ps1 -Kind Headless -MinecraftVersion 1.21.1 -IsolatedRun -Checkout $PWD.Path -Run {
    python -B $probe $runtime $archive $jar
    if ($LASTEXITCODE) { throw 'Practice interaction check failed' }
}
```

The runner checks the archive and JAR digest, compiles a server-only probe and extracts a new private copy. Look for `PASS <count> stations` followed by `PASS server shutdown`. The printed directory retains `logs/latest.log` and `probe.result`. A failure includes the station index and phase.

The embedded player checks the actual hotbar, selected slot, spawn, sign lines and every barrel slot. It transfers the held stack to the barrel and logs back in carrying a named control. Before the first new interaction it checks the empty hand slot, selected control, transfer and location.

The probe sends use-on packets to the button and checks power, release and command execution. Separate refusal cases cover extra cargo, renamed stock, a container in the last plot cell and an animal crossing the edge. The player retries after moving the animal, checks partial and complete depletion, neighboring stock and drops, then rejoins with a completely empty inventory. Each station gets two consecutive presses. The second press must leave the same stock, no extra animals or drops, the original nearby cow and a reusable button. Test the mod-specific controls and visual feedback separately. Record the exact build, exercise and observations for a human result.

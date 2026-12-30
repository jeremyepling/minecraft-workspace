# Private 26.1.2 profile probe

Run one loader at a time from the installed workspace in PowerShell 7 on Windows.

```powershell
./Invoke-ProfileProbe.ps1 -Loader fabric
./Invoke-ProfileProbe.ps1 -Loader neoforge
```

The reviewed 2026-12-29 inputs are the local exports under
`.tmp/2612-gameplay/inputs/fabric.zip` and `.tmp/2612-gameplay/inputs/neoforge.zip`.
Use `-InputZip` for a relocated copy, `-Meta` for the Modrinth metadata root
if the profiles directory does not point into the same installation, and
`-Workspace` for the installed launcher when testing a Workbench feature checkout.
`-PrepareOnly` verifies the pack and compiles the adapter without starting a client.
Skip missing inputs. Never fetch, update or repack an archive for this check.

Each run creates `.workbench/profile-probes/<id>`. The script checks the reviewed
manifest through `workbench_packs` and rejects unlisted files and mismatched
SHA-512 values. It compiles against the staged mod jars and cached 26.1.2 libraries
with Workbench Java 25. It supplies local test identity and private options.
Minecraft and mods can attempt their normal background service checks.
The driver reads no account tokens, existing saves or live profile options.

Two separate guarded ScriptedClient reservations cover a fresh flat world
and a second JVM reopening that same save. Both need hidden mouse and muted
sound markers. Fabric 0.20.1 must show the Axiom introduction on first entry
only. Only that screen is dismissed. NeoForge 26.1.2.130 must report production
discovery through FML. Its patched game jar belongs on the compiler classpath
only.

The fresh case places FloraFauna moss, orders an owned Frenchie to sit, then
equips a Creative Mallet in Survival with one wool sample. In-game Attack pins
the first cell. A three-cell preview must leave the world untouched. Use must
build exactly the three red wool cells while preserving the supports, end
guards and sample. One Hammer strike must leave a 3×3 opening with its
perimeter and backing intact. Reopen verifies the Mallet and Hammer changes
on both client and integrated server before any setup can reconstruct them.

Inspect `plan.json` and `game/launch-{fresh,reopen}.log`. Require both
`game/probe-{fresh,reopen}.txt` pass records and clean launcher exits.
A successful compile or client return alone proves no gameplay. This covers
the archived mods and integrated server only. Wands is an inventory check.
The probe does not establish shader compatibility, dedicated joins, current
main parity or release readiness.

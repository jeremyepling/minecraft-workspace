# Version parity across the standalone mods

Accepted

Workbench resolves Gradle and game runtimes separately. The [Field Day targets](../../worlds/field-day.json) determine Java for each game and reviewed modpack. The standalone build plugins require JDK 25 even for a Java 21 game. See [Java selection](../workbench.md#java-selection). Block & Brush owns the standalone Survival inventory read by CI and Workbench. Updating a registration includes updating that inventory.

Block & Brush, Hammer, Frenchies and FloraFauna integrate first on 1.21.1 NeoForge. Every supported version receives the same player actions, UI, saved behavior and checks on both Fabric and NeoForge. A missing provider may remove only the behavior that needs that provider.

The registry’s `iterationTarget` matches Riverside’s Minecraft version and loader. Run fast checks and preview the Brine pack client and Building Wands on this target too. Keep previews in a separate `1.21.1 NeoForge` instance. [Riverside delivery](015-riverside-updates.md) still verifies published updates independently. Fixed-version persistence, media and lab fixtures retain their own runtimes.

Keep gameplay in the owning mod. Share one scenario and isolate differences in game APIs, loader registration and resources behind small adapters. Each checkout declares its build targets in `versions/<game>-<loader>/gradle.properties`. The family uses the [Field Day target list](../../worlds/field-day.json) to detect missing versions and expects both loaders. Adding a version means adding its recipe, ports, workflow and release metadata together. No new runtime dependency is required.

Run the [parity check](../testing.md) for each affected checkout. Verify the player-visible change with the smallest suitable fixture on the applicable targets. Report a skipped provider or client check separately from a passing build. Profile installation remains a separate step for the selected test instance.

[Architecture](../../ARCHITECTURE.md)

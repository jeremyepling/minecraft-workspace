# Parallel checks follow project ownership

The [project inventory](../workbench-pilot.md) uses the ecosystem registry and Git worktrees. Workbench coordinates one submission per project and revision. Independent jobs can overlap. Existing checkout leases, guarded JVM launches, modpack reservations and the mouse guard remain in force.

Riverside owns its exact Modrinth pack and authored campaign. Modpack Toolkit owns the shared Python campaign compiler and profile utilities. Factory Field Guide owns the renderer and relay. Brine owns its game adapter and private host. Cross-project tests use the compiler and renderer commits pinned in the pack and disposable pack files. A pack workflow cannot install, repair, launch or publish a pack. Wands and Toolkit retain their own build rules. The queue reports offline checks separately from parity, deployment and playtesting.

Keep the private dashboard and staging directories outside the mod registry. They present or hold working state and have no player-facing build of their own.

# Stable Test World

In **26.1.2 Fabric**, **26.1.2 NeoForge** and **26.3 Fabric**, create a world as usual. The profile includes a mod that applies the rules automatically on a world's first tick, before its age advances. It leaves existing, played worlds alone. Disable **Stable Test World** in the launcher's mod list if you want to create a world with vanilla defaults.

For **1.21.11 NeoForge** and **26.3 NeoForge**, open **Create New World → More → Data Packs → Open Pack Folder**. Copy `playtest/Stable Test World.zip` from the installed profile into that folder. Return to the game, move **Stable Test World** to the selected list, and finish creating the world. Use the ZIP from the profile for that Minecraft version.

On first load, the setup clears the weather and sets the Overworld to noon. It stops weather and daylight from advancing, sets the fire spread radius to zero, and disables mob griefing. The setting changes are saved with the world. The setup applies them once, so later edits to the world settings survive a reopen or `/reload`.

Other rules keep their usual values. For survival-based tests, `minecraft:keep_inventory` can make death recovery quicker, and `minecraft:respawn_radius` set to `0` can make spawn checks repeatable. Leave those at their defaults when testing item loss or normal respawning.

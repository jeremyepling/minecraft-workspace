# Stable Test World

For a new playtest world with steady conditions, open **Create New World**, select the **More** tab, and open **Data Packs**. Click **Open Pack Folder**, then copy `playtest/Stable Test World.zip` from the installed profile into that folder. Return to the game, move **Stable Test World** to the selected list, and finish creating the world. Use the ZIP from the profile for that Minecraft version.

On first load, the pack clears the weather and sets the Overworld to noon. It stops weather and daylight from advancing, sets the fire spread radius to zero, and disables mob griefing. The setting changes are saved with the world. The pack applies them once, so later edits to the world settings survive a reopen or `/reload`. Every new world that needs these settings should select the pack during creation.

Other rules keep their usual values. For survival-based tests, `minecraft:keep_inventory` can make death recovery quicker, and `minecraft:respawn_radius` set to `0` can make spawn checks repeatable. Leave those at their defaults when testing item loss or normal respawning.

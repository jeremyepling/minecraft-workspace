Read C:\code\minecraft\AGENTS.md for the shared project layout, parallel feature work, checks, and the requirement to push completed feature branches.

Edit the source of this guide and shared tools in [the workspace configuration checkout](../workspace-config/README.md), then install the updated files here.

The assigned publishing owner verifies the remote branch before reporting completion.

Keep playtests headless by default. For a check that requires the visible Minecraft 26.3 NeoForge client, use the [playtest profile workflow](skills/minecraft-playtest-profile/SKILL.md) when the saved settings and add-ons are relevant. Apply the profile before launching and save updated preferences after the player's instance writes them to disk.

For image-to-Minecraft work, follow the [Image Reconstruction agent guide](../minecraft-image-reconstruction/AGENTS.md). It links to the offline runners and fixture restoration instructions.

For building palettes from reference images, start with `tools/block-palette/Run-Palette.ps1` and its README. Use the cached versioned atlas and ranked samples, then make one build pass and compare one same-camera screenshot unless the user asks for further iteration.

Read C:\code\minecraft\AGENTS.md for the shared project layout, parallel feature work, checks, and the requirement to push completed feature branches.

Edit this guide, shared skills, agent definitions, worktree templates and tools in [the workspace configuration checkout](../workspace-config/README.md). Run its installer with `-InstallCodex` to update the runtime files and Codex copies. Use `-Check -InstallCodex` to verify the installation, then commit and publish the source changes.

The assigned publishing owner verifies the remote branch before reporting completion.

Keep playtests headless by default. For a check that requires the visible Minecraft 26.3 NeoForge client, use the [playtest profile workflow](skills/minecraft-playtest-profile/SKILL.md) when the saved settings and add-ons are relevant. Apply the profile before launching and save updated preferences after the player's instance writes them to disk.

Manual playtesting defaults to the 26.1.2 Fabric and NeoForge Modrinth profiles. Use `./Build-PlaytestMod.ps1 -Checkout <feature-checkout>` to package both loaders for a local change. The installed Gradle hook also handles ordinary single-loader builds. Use [the profile skill](skills/minecraft-playtest-profile/SKILL.md) for profile setup and the interactive full-pack refresh.

For image-to-Minecraft work, follow the [Image Reconstruction agent guide](../minecraft-image-reconstruction/AGENTS.md). It links to the offline runners and fixture restoration instructions.

For building palettes from reference images, start with `tools/block-palette/Run-Palette.ps1` and its README. Use the cached versioned atlas and ranked samples, then make one build pass and compare one same-camera screenshot unless the user asks for further iteration.

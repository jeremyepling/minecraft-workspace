Read the adjacent AGENTS.md when present for this branch's development instructions. On this PC, C:\code\minecraft\AGENTS.md governs worktree assignments and local testing. Run independent work in parallel. Its resource-specific rules supersede historical worker caps, numbered-slot requirements and blanket client serialization.

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

For Wands installed-profile delivery use `workspace/Build-PlaytestMod.ps1 wands` from the Minecraft root. It selects the integrated `playtest` branch. Run feature verification in the assigned checkout and report its revision separately.

For a build requested for Jeremy's manual testing, follow C:/code/minecraft/workspace/skills/minecraft-playtest-profile/SKILL.md and verify the Gradle sync output for each intended 26.1.2 loader. Use -PskipPlaytestSync for disposable package checks.

Follow the shared GitHub publishing rules. The publishing owner commits and pushes completed changes to the verified Jeremy-owned remote before reporting completion.

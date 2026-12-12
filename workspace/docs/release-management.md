# Coordinated releases

Use [release inventory](../skills/minecraft-release-maintenance/SKILL.md) to compare supported targets. Run the affected build matrix, verify standalone startup, then exercise each affected relation. Verify pins against the actual toolkit commit first. Publish that commit before a consumer references it. For a staged integration, keep the optional protocol compatible during the interval between merges.

The installed 26.1.2 profiles receive the four standalone main builds plus Wands playtest through Build-PlaytestMod. Check both loaders with Get-MinecraftHealth -Profiles. A stale or queued installation needs verification after the launcher releases the jar. Keep user preferences, personal worlds and exports local. Use the explicit refresh command to rebuild archives. Historical 1.21.11 remains separate. Do not infer a publication or upstream PR from a modpack refresh.

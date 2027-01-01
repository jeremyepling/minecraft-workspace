---
name: minecraft-ecosystem
description: Resolve Minecraft project ownership, consumers, test partners and release impact across repositories.
---

For Frenchies, Hammer, Block & Brush and FloraFauna, check the owning mod's Field Day recipe against the actual target and loaded providers before using a shared test world. Follow [the Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Read the installed workspace ARCHITECTURE.md and registry. Run Get-MinecraftStatus -Offline for actual checkouts, Get-MinecraftRelationships -Mod for local boundaries, and Get-MinecraftImpact -Mod or -Module for consumers. Inspect each owning checkout’s AGENTS, ARCHITECTURE, INTEGRATIONS and docs/testing files. Use the upstream guidance for Wands. Check the actual target and pin before editing.

Choose standalone, headless and combined checks from the affected contracts. Use Test-MinecraftEcosystem and the evidence workflow in workspace/docs/testing.md. Report tested commits, loader, real loaded mod IDs and gaps. Keep unrelated repositories untouched.

Follow the [version parity scope](../minecraft-version-parity/SKILL.md) for standalone mods. Keep experiments on 1.21.1 NeoForge. Send scope questions to the coordinator. For a full pass, trace the shared implementation and regression case across every declared target. Check loader registration, target overlays and generated resources for omissions.

## brine client

Use the registered brine checkout or its assigned worktree and workspace/docs/brine.md. Invoke-MinecraftParity.ps1 runs shared Node tests and pack-client builds on the selected targets. Use a matching private host and disposable singleplayer client for gameplay. Keep the 26.3 Fabric lab separate. Field Day, integrated mod suites and toolkit pins apply to the gameplay mods.

Compare the consumed moduleSources entries in Workbench ownership before recommending a Toolkit repin. A missing source set is unknown. Verify package relocation independently. See [merge and gameplay evidence](../../docs/verified-delivery.md).

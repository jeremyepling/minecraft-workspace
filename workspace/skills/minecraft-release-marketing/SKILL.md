---
name: minecraft-release-marketing
description: Write or audit standalone Minecraft mod READMEs, release notes, listing copy, screenshots and GIF shot lists using committed changes and gameplay evidence.
---

Start in C:/code/minecraft/workspace. Follow the [marketing workflow](C:/code/minecraft/workspace/docs/release-marketing.md). Run `python -B tools/workbench.py marketing audit frenchies` and `python -B tools/workbench.py marketing packet frenchies --base <prior-release>` with the actual mod and known release base. Use `--checkout` for a registered feature checkout. Audit reads committed files. Compare pending edits separately and recheck after commit. With no known release base, treat the commit list as context only.

Lead with what a player can accomplish and why this mod is distinctive. Use four concrete benefits, one memorable gameplay moment and short feature sections. Keep the page about this mod. Link detailed controls, recipes, exclusion tables and technical setup from appropriate guides. Preserve links to existing guides, clips and captions. Mention third-party integrations only where supported. For Frenchies introduce Sophisticated Backpacks, Farmer’s Delight and Create briefly, then show their optional interactions near the bottom with target caveats.

Use the mod-specific shot list. Put one hero loop after the opening benefits. Show action and result in about 5–8 seconds. Label still montages and earlier footage accurately. Request real captures through the guarded playtester using independent saves, actual provider versions and an explicit shot list. Keep original files and evidence IDs until the selected exports are verified. Check first and last frames, legibility, alt text and playback. Never claim a proposed shot was captured.

Draft release notes from the verified range, including requirements, observable changes, compatibility and known limitations. Separate future work from shipped features. Provide the revised copy or scoped edits requested, the evidence used, and open questions about claims or assets. Leave approval and publishing to the coordinator.

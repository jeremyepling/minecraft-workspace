---
name: minecraft-release-marketing
description: Write or audit standalone Minecraft mod READMEs, release notes, listing copy, screenshots and GIF shot lists using committed changes and gameplay evidence.
---

Use **Block & Brush** with the tagline “An artisan’s toolkit for Minecraft”. Its GitHub repository is [block-and-brush](https://github.com/jeremyepling/block-and-brush). Use the local key `builders-workshop` in Workbench commands.

Start in C:/code/minecraft/workspace. Follow the [marketing workflow](C:/code/minecraft/workspace/docs/release-marketing.md). Run `python -B tools/workbench.py marketing audit frenchies` and `python -B tools/workbench.py marketing packet frenchies --base <prior-release>` with the actual mod and known release base. Use `--checkout` for a registered feature checkout. Audit reads committed files. Compare pending edits separately and recheck after commit. With no known release base, treat the commit list as context only.

Use the finished Frenchies README as a reference for pacing and personality. Lead with what a player can accomplish and why this mod is distinctive. Give each distinct benefit a bullet with no fixed count or maximum. Follow with a memorable scene and short feature stories. Keep the page about this mod. Link detailed controls, recipes, exclusion tables and technical setup from appropriate guides. Preserve links to existing guides, clips and captions. Mention third-party integrations only where supported. For Frenchies introduce Sophisticated Backpacks, Farmer’s Delight and Create in the overview or a bullet, then show their optional interactions near the bottom with target caveats.

Use the mod-specific shot list. Lead with a still or clip after the benefits or in the first story. Show action and result in about 5–8 seconds per loop. Label still montages and earlier footage accurately. Inspect the Marketing view for changed paths and existing drafts. Run `python -B tools/workbench.py marketing scenes hammer` with the actual mod. Request the matching `marketing record` command from the guarded playtester. Use `marketing render` on the saved take for different cuts or a full-resolution still. Keep independent saves, actual provider versions, original files and evidence IDs. Check first and last frames, legibility, alt text and playback. Verify that the action actually appears in the cut before describing it.

Draft release notes from the verified range, including requirements, observable changes, compatibility and known limitations. Separate future work from shipped features. Provide the revised copy or scoped edits requested, the evidence used, and open questions about claims or assets. Leave approval and publishing to the coordinator.

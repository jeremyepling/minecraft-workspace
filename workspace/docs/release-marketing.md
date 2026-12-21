# Release marketing

Run from the installed `workspace` folder. Choose `hammer`, `builders-workshop`, `florafauna` or `frenchies`. The audit reads the registered checkout’s committed HEAD. Use `--checkout` for a feature worktree.

```powershell
python -B tools/workbench.py marketing audit frenchies
python -B tools/workbench.py marketing packet frenchies --base <previous-shipped-commit>
python -B tools/workbench.py marketing packet frenchies --base <previous-shipped-commit> --output .workbench/frenchies-draft.md
```

An explicit output path needs an existing parent directory and a new filename. The packet includes the pinned revision, source version, declared targets, recent commit context or the supplied release range, current copy, release-note prompts, guide links, a mod-specific shot list, and Workbench captures associated with that revision. When you know the previous shipped revision, use `--base` to keep the draft scoped to the release. Review the actual artifact’s version before writing the publish copy.

The audit checks opening structure, committed relative targets and Markdown anchors, linked guides, installation versions and loaders, and likely cross-promotion. It inventories linked and embedded media and flags missing alt text. `BLOCKED` means a README or local link needs repair. `UNKNOWN` means the source could not be read. `REVIEW` calls for editorial, compatibility, or media review. Individual `PASS` entries describe mechanical checks. The Markdown and HTML checks cover common README markup. Preview complex markup and remote assets on the host.

Use the [Frenchies page](https://github.com/jeremyepling/frenchies#readme) as a reference for pacing. Explain what makes this mod special. Give each distinct player benefit a bullet with no fixed count or cap. Lead with a memorable still or clip after the bullets or in the first feature story. Place feature loops beside the action they show. For Frenchies, mention Sophisticated Backpacks, Farmer’s Delight and Create in the overview or an opening bullet and give their optional features and compatibility caveats a section near the bottom.

Capture one clear action and result per 5–8 second loop. Record the revision, target, loader, optional providers and evidence path. Verify playback, readability, meaningful alt text, and any earlier-version label. A registered Workbench screenshot provides scene provenance for review. Use the protected [scripted client workflow](testing.md) for new gameplay captures. Once the copy and media are approved, follow the owning repository’s publishing workflow.

## Replay and cut a scene

Run from the installed workspace. Start with the scene list and look for a saved take before launching a client. These are the mods’ existing scripted scenes. The release packet also suggests creative shots that may need a new fixture or different framing.

```powershell
python -B tools/workbench.py marketing scenes hammer
python -B tools/workbench.py marketing takes hammer
$run = python -B tools/workbench.py marketing record hammer stair-outline | ConvertFrom-Json
$take = $run.takes[0]
$take.render
python -B tools/workbench.py marketing render $take.take --start 1 --still
python -B tools/workbench.py marketing render $take.take --start 0 --duration 5 --width 640
python -B tools/workbench.py refresh
```

The playtester uses JDK 25 on PATH and a clean primary checkout or registered `--checkout`. Add `--offline` for cached Gradle inputs. Hammer, Frenchies and FloraFauna use fresh standalone [Field Day](test-worlds.md) copies. Block & Brush builds its disposable Brush Studio. The recorder runs inside the hidden 26.3 Fabric client and samples the game framebuffer at up to 10 fps for the first 45 seconds after joining. For a late action, pass `--delay 45` to record the next window. Each client phase gets its own take. Check the scene log, loaded mod list and frames before using a cut.

For a close view of a Frenchie delivering a parcel, run `python -B tools/workbench.py marketing record frenchies couriermedia`. Frenchies frames the departure and the handoff at the bed with the HUD hidden. Workbench checks the guarded run, the successful parcel collection and both numbered sequences before joining them into one take at 15 fps. It drops the first frame after each camera switch. The scene controls recording, so omit `--delay`. The general `delivery` scenario remains separate.

Each take in `.workbench/showcase/takes` keeps the guarded client log and a manifest of the source revision, scene, timing, loaded versions and frame checksums. Use the returned render command for a cut that fits the recording. Adjust the start in seconds and whole-second duration to trim it. Stills keep the original resolution. GIFs require FFmpeg on PATH, at `.tools/showcase/ffmpeg.exe` or via `--ffmpeg`. The exporter samples by timestamp, uses a per-clip palette and checks that the GIF decodes. Drafts and receipts stay under `.workbench/showcase/drafts`. Rerendering creates a new draft and preserves earlier cuts.

For archived 26.3 Fabric footage, use `marketing import frenchies bubbles --source evidence/frenchies/showcase-media-9c9b2674 --prefix bubbles --fps 15` after the Workbench script name. Supply the desired playback rate. The source under that mod’s evidence folder must include the guarded phase-1 log and sequential PNGs in `screenshots` beginning with `bubbles-0000.png`. Imported takes stay historical even if the current checkout is clean.

## Review before a release

Open **Marketing** in the [dashboard](workbench.md) and expand the mod’s **showcase** row. It previews the latest local GIF and still per scene, offers repeatable commands and lists changed paths. The audit compares a draft’s source revision or a committed README asset’s last edit with the candidate. That edit date only establishes a comparison point. Runtime source, resources and build changes prompt review. README edits and test-only changes leave existing footage alone. Review any missing, altered or unverified draft. Inspect each flagged visual before deciding whether to recapture it. The audit, dashboard and release export never launch the game or publish media.

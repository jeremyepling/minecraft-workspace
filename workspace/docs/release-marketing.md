# Release marketing

## Prepare marketing

This is a separate task before launch. A request like “Prepare marketing for Hammer” uses the same steps for any standalone mod. In the installed workspace run `python -B tools/workbench.py marketing prepare <mod>` with a registered key. Use `--base` for the previous release when known. Select `--plan-only` to skip the films.

Each invocation creates a new private folder in `.workbench/marketing/<mod>/`. It includes the editable launch plan, listing notes, shots, script and a fresh outreach template. Keep existing contact history and use it to avoid duplicates. A committed production gets rebuilt and verified. Approved reference files are packaged under Media. For a new project use the generated draft timeline and follow [production](#reusable-trailer-production) for footage and editing. Revisit the hook, actual claims, verified links, pack targets, creator pitches and announcement timing before sending anything.

The release report checks only the presence of a matching plan in addition to its normal evidence checks. The generated plan does not certify that filming, testing or publishing is complete. For the private copy and portable drafts follow [media recovery](release-recovery.md).

## Audit existing materials

Run from the installed `workspace` folder. Choose `hammer`, `builders-workshop`, `florafauna` or `frenchies`. The audit reads the registered checkout’s committed HEAD. Use `--checkout` for a feature worktree.

```powershell
python -B tools/workbench.py marketing audit <mod>
python -B tools/workbench.py marketing packet <mod> --base <previous-shipped-commit>
python -B tools/workbench.py marketing packet <mod> --base <previous-shipped-commit> --output .workbench/overview-draft.md
```

An explicit output path needs an existing parent directory and a new filename. The packet includes the pinned revision, source version, declared targets, recent commit context or the supplied release range, current copy, release-note prompts, guide links, a mod-specific shot list, and Workbench captures associated with that revision. When you know the previous shipped revision, use `--base` to keep the draft scoped to the release. Review the actual artifact’s version before writing the publish copy.

The audit checks opening structure, committed relative targets and Markdown anchors, linked guides, installation versions and loaders, and likely cross-promotion. It inventories linked and embedded media and flags missing alt text. `BLOCKED` means a README or local link needs repair. `UNKNOWN` means the source could not be read. `REVIEW` calls for editorial, compatibility, or media review. Individual `PASS` entries describe mechanical checks. The Markdown and HTML checks cover common README markup. Preview complex markup and remote assets on the host.

Explain what makes this mod special. Give each distinct player benefit a bullet with no fixed count or cap. Lead with a memorable still or clip after the bullets or in the first feature story. Place feature loops beside the action they show. For Frenchies, mention Sophisticated Backpacks, Farmer’s Delight and Create in the overview or an opening bullet and give their optional features and compatibility caveats a section near the bottom.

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

## Reusable trailer production

Open **Marketing → showcase** for a mod. Download its shot list or copy a request for Codex. The dashboard and `minecraft_marketing` report the creative brief, recorded source revision, durations and reference hash availability. They never start Minecraft, read cloud files, enqueue a job or publish. Run commands from the installed workspace. Substitute `hammer`, `builders-workshop`, `florafauna` or `frenchies`.

### Rebuild an existing production

```powershell
python -B tools/workbench.py marketing render frenchies --output .workbench/productions/frenchies/take-1
python -B tools/workbench.py marketing verify frenchies --output .workbench/productions/frenchies/take-1
python -B tools/workbench.py marketing package frenchies --output .workbench/productions/frenchies/take-1
```

Use a fresh output folder for each render. Omitting `--output` uses `.workbench/productions/<mod>/<edition>`. All three commands read the committed `docs/marketing/production.json` and the script from the registered checkout. Pass `--checkout` for a feature worktree. Outputs stay local. A failed render may leave partial results. Keep them for diagnosis and use a new directory.

Use Windows with PowerShell 7, Python 3.11 or newer and a trusted FFmpeg build with libx264. Install it at `.tools/showcase/ffmpeg.exe` or pass `--ffmpeg`. Check its SHA-256 against the recipe first. Frenchies uses FFmpeg 6.0 essentials. The default private library root is `Minecraft Mod Media` inside OneDriveConsumer, falling back to OneDrive. Use `--library` to point to that folder in a restored copy. Ensure the files are locally readable. The renderer never executes tools from the library.

### Create a production

1. Run `python -B tools/workbench.py marketing start hammer`. Inspect the new draft folder. The shot plan uses the mod's own highlights. The suggested 14- and 26-second timelines share the same clips and a two-second end card. Edit the cuts, captions, palette, edition, provenance and script before recording. The plan alone supplies no footage.
2. Check `marketing scenes hammer` and `marketing takes hammer`. Have the assigned playtester run `marketing capture hammer throw-input` for new material. This aliases the guarded record command. Confirm the hidden input guard, all-sound mute marker and the correct build. Keep actual scene results separate from staged footage. Use the scenario author for missing fixtures.
3. Run `marketing render <take-id> --clip --start 0 --duration 5` to export a silent 1280×720 H.264 source at 30 fps. A still uses `--still`. The default remains GIF. Keep source takes and their provenance. Use an original or authorized soundtrack and a PNG thumbnail. The last clip supplies the animated title. Each mix is a cut-length AAC track in M4A. Review both mixes and both end cards.
4. Collect the named inputs in a flat folder separate from the mod checkout. In `draft.json`, specify zero-based start frames and positive frame counts. Use `null` for no caption, `title` for the pre-rendered logo, or a caption ID. Adjacent equal IDs share a card. The pixel cards accept short lines at bottom left or top right. Keep the script and shot provenance accurate for mixed revisions.
5. Run `marketing index hammer --draft <draft-folder> --source <inputs>` to generate an unapproved `production.json`. It hashes the selected files and encoder. Review and commit only that file, `Script.txt` and public notes under the owning mod's `docs/marketing/`. Keep secrets, personal paths, contacts, binaries, logs and private release plans out of Git.
6. Run `marketing preserve hammer --checkout <worktree> --source <inputs>`. This copies only pinned inputs to `<mod>/sources/<edition>` with SHA-256 readback. Repeating checks existing content. Use a new edition to change inputs. For curated raw footage, editable art and private planning files use `marketing archive hammer --edition <new-id> --source <curated-folder>`. This writes a separate private snapshot and checksum index. Check the local OneDrive client's sync status separately. Never delete the originals based solely on copy success.
7. Render the draft. Review the decoded films, script, subtitles, thumbnail, provenance and rights. After editorial selection, commit the reported hashes under `approved` in the recipe. This records the chosen files only. Verify and package the same directory. The ZIP allowlist contains only the thumbnail, script, named MP4s and SRTs. Missing or changed files stop packaging. Recheck any changed shots before reusing a previous production. Public distribution is a separate decision.

The dashboard also offers **Download edit plan**. This saves the starter JSON for the selected mod. Rename it to `draft.json` and pair it with the shot list as `Script.txt` when working outside the CLI. The palette comes from `marketingPalette` in the ecosystem registry. Adjust it in the draft before indexing. The dashboard plan always starts a new edit. Use the committed production file to reproduce an existing cut.

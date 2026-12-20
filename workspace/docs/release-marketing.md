# Release marketing

Run from the installed `workspace` folder. Choose `hammer`, `builders-workshop`, `florafauna` or `frenchies`. The audit reads the registered checkout’s committed HEAD. Use `--checkout` for a feature worktree.

```powershell
python -B tools/workbench.py marketing audit frenchies
python -B tools/workbench.py marketing packet frenchies --base <previous-shipped-commit>
python -B tools/workbench.py marketing packet frenchies --base <previous-shipped-commit> --output .workbench/frenchies-draft.md
```

An explicit output path needs an existing parent directory and a new filename. The packet includes the pinned revision, source version, declared targets, recent commit context or the supplied release range, current copy, release-note prompts, guide links, a mod-specific shot list, and Workbench captures associated with that revision. When you know the previous shipped revision, use `--base` to keep the draft scoped to the release. Review the actual artifact’s version before writing the publish copy.

The audit checks opening structure, committed relative targets and Markdown anchors, linked guides, installation versions and loaders, and likely cross-promotion. It inventories linked and embedded media and flags missing alt text. `BLOCKED` means a README or local link needs repair. `UNKNOWN` means the source could not be read. `REVIEW` calls for editorial, compatibility, or media review. Individual `PASS` entries describe mechanical checks. The Markdown and HTML checks cover common README markup. Preview complex markup and remote assets on the host.

Review each change as a player outcome using the pinned guides and observed gameplay. Use a descriptive overview and four distinct benefits, then feature sections that show what players can accomplish. Keep the hero below the opening bullets, with feature loops beside the corresponding player outcomes. For Frenchies, mention Sophisticated Backpacks, Farmer’s Delight and Create in the opening and give their optional features and compatibility caveats a section near the bottom.

Capture one clear action and result per 5–8 second loop. Record the revision, target, loader, optional providers and evidence path. Verify playback, readability, meaningful alt text, and any earlier-version label. A registered Workbench screenshot provides scene provenance for review. Use the protected [scripted client workflow](testing.md) for new gameplay captures. Once the copy and media are approved, follow the owning repository’s publishing workflow.

---
name: minecraft-release-readiness
description: Assess whether a Hammer, Frenchies, FloraFauna or Block & Brush revision is ready for release. Use to prepare a candidate packet or review evidence before publishing.
---

Never run a third-party modpack test unless Jeremy explicitly requests it, including during release preparation. Only then use -ThirdPartyPackRequested with the guarded launcher.

From C:/code/minecraft/workspace run `python -B tools/workbench.py release --mod hammer` with the actual project, or use `minecraft_release`. Confirm the primary revision matches the intended candidate. Use the [release report guide](C:/code/minecraft/workspace/docs/release-readiness.md) for the evidence rules.

- During release preparation only, compare the relevant [third-party test packs](C:/code/minecraft/workspace/docs/workbench.md#third-party-test-packs) with official stable release metadata. Report local and published versions with the source. Keep coverage tied to the version tested. Never automatically download, update or remove a pack.
- Check the version, all supported game and loader targets, latest clean parity, jar names and digests. A changed tree or missing artifact requires fresh evidence. Check recorded CI failures for the exact public candidate. Preserve release blockers and use the existing 3 AM review for hosted triage.
- For mods registered with `packagedServer`, check the release report's `packagedServers` coverage. Import exact-revision restart receipts with `server-record` as documented in the release report guide. Keep stock pack, adjusted server and local world results separate. Include workload and baseline when quoting performance. Keep a hosted failure visible after a passing local replay.
- Review the [watch](C:/code/minecraft/workspace/docs/regression-watch.md) log, generated cases, live interactions and restarts. Check the original acceptance case and each applicable provider, client and cross-mod scenario separately. A representative success leaves the other target rows open. Give the coordinator a precise uncovered assertion, target and fixture.
- Inspect the [dependency watch](C:/code/minecraft/workspace/docs/dependency-watch.md). Distinguish proposed versions from installed pins and verified runtime combinations. Use minecraft-release-maintenance for a supported release transition.
- Check marketingPlan against the candidate. Missing, empty or older plans need review. Report Prepare marketing as a separate task. A release check or export must never start it. Use `release --mod <mod> --export` for the evidence packet when requested. A current plan establishes presence only. Review the actual media and editorial approval independently.

Report the decision with specific blockers, review items and the local packet path if generated. Keep release publication with the coordinator under the owning project's workflow. A generated packet, editorial review or READY report conveys no publishing permission.

For a trailer release, follow the [production workflow](C:/code/minecraft/workspace/docs/release-marketing.md#reusable-trailer-production). Inspect the current committed recipe and marketing verify results. Distinguish an exact edit rebuild from a new capture. Check the selected scenes against gameplay changes since their actual recording revisions, and confirm only approved public outputs enter the ZIP. Report private archive readback and OneDrive sync separately. Existing release reports stay read-only.

Recheck the READY record against the protected annotated tag using release --mod <mod> --strict --verify-tag before approval. Follow [production binding](../../docs/release-binding.md). A private review can change after the tag is made. See [merge and gameplay evidence](../../docs/verified-delivery.md).

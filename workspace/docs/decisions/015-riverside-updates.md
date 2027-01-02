# Verified gameplay updates for Riverside

Workbench checks the published GitHub main branches of Hammer, Block & Brush, Frenchies, FloraFauna and Brine. It reads the exact commit's mod_version or Brine pack-client/version.txt and compares numeric versions with the published Riverside manifest. A successful clean main playtest build starts a hidden helper that checks for that exact commit on GitHub immediately and every 15 seconds for up to 15 minutes. Once published, it wakes the existing scheduled task. A busy task is retried. The build does not wait. Feature builds, unpublished commits and unchanged versions cannot trigger a promotion. Remote-only commits can be fetched without changing the checked-out branch. Brine sync wakes the same watcher after verified main deployment. It leaves the Riverside JAR and repair cache to the approved pack installer. Riverside's five-minute [repair](014-riverside-repair.md) continues to replace missing files.

## Enable on this PC

After installing the workspace and enrolling the existing 1.21.1 NeoForge Riverside instance in automatic repair, sign in to Codex locally and run the following in PowerShell 7 from the installed workspace.

```powershell
python -B tools/playtest/riverside_updates.py
./Enable-RiversideUpdates.ps1
```

The first command previews the published differences. The second registers and starts **Minecraft Workbench - Riverside gameplay updates** under the current Windows user. It checks at sign-in and every five minutes while signed in. A single run owns the watch lock. Use `./Enable-RiversideUpdates.ps1 -Disable` to disable future checks. A run already in progress can finish. The existing `%LOCALAPPDATA%\Riverside\Pause.txt` also pauses polling and blocks installation until removed.

## How delivery works

1. Workbench selects one new pin at a time and starts a local GPT-6.2 Sol agent at medium reasoning using Codex's workspace sandbox and approval review. The [agent procedure](../riverside-agent.md) calls for clean build receipts, a private export, an isolated protected Survival run, recipe and campaign checks, scoped review, and publication of the Riverside sources. The private archive stays on this PC. A failed verification backs off only that revision and Workbench tries the other eligible mods immediately in the same pass. A failed source lookup also leaves the others eligible. An interrupted publication must recover the exact changes since the installed base before advancing main.
2. After verification the agent submits `python -B workspace/tools/playtest/riverside_updates.py --queue BASE VERIFIED SURVIVAL` from the Minecraft root. The first two arguments are the previous and new Riverside commit hashes. The last is the successful trial directory next to its stage. Use the real Windows profile and LocalAppData. The handoff verifies both pinned dependencies, the published main commits, Full build hashes, the Riverside project job, the protected F6 and rejoin check, loaded recipes and every entry of a fresh private export. It rejects changes to other pins.
3. Workbench rechecks the queued release, registered instance and Windows client activity. A busy or unknown client leaves delivery queued. A following candidate includes those pins in its export. Only a fully verified cumulative release can replace the waiting receipt. A failed follow-up leaves the approved release queued. Under the shared per-profile lock it checks the installed jars and matching repair files, backs them up under `.playtest-builds`, and replaces only the approved versions. It verifies each SHA-512 against the private archive, receipt and repair copy. Settings and saved games stay in place. Failed writes roll back the batch. A newer standalone version cannot displace an already approved Riverside release. A change to Riverside main itself returns to verification with the original installation base.
4. Check `%LOCALAPPDATA%\Riverside\gameplay-updates\status.json` for the latest check, `installed.json` for the last delivered hashes and jobs, and `agent-result.txt` for the agent's report. Pending delivery retries each check. The dashboard shows the published, preview and installed versions, state and a short diagnosis per mod. The local promotions.json holds each retry deadline and `agent-result-<mod>.txt` preserves the last failed report. Retries start after an hour and double up to a day per revision. Inspect conflicts before retrying. Keep local Riverside main clean and aligned with GitHub. Keep earlier private archives for recovery.

## Failure comparison

After a protected Survival failure the verification agent automatically requests the same guarded run on a disposable copy of the installed baseline. The [comparison procedure](../riverside-agent.md#failed-survival-check) checks the profile's actual jar hashes, the trial manifests and the candidate build receipts. Workbench compares the probe phase, exception cause and call sites and binds both log hashes to the active attempt. A matching failure is evidence of a baseline problem. A passing baseline alone cannot establish causation. Neither outcome waives the required successful candidate trial. Raw logs and diagnostic files stay local.

Run `python -B -m unittest discover -s tests -p "test_riverside*.py"` in the installed workspace to exercise the handoff with temporary profiles.

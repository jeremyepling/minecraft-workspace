# Verified gameplay updates for Riverside

Workbench checks the published GitHub main branches of Hammer, Block & Brush, Frenchies and FloraFauna. It reads the exact commit's mod_version and compares numeric versions with the published Riverside manifest. A local build or an unchanged version does not start an update. Remote-only commits can be fetched without changing the checked-out branch. Brine keeps its own deployment and voice listener. Riverside's five-minute [repair](014-riverside-repair.md) continues to replace missing files.

## Enable on this PC

After installing the workspace and enrolling the existing 1.21.1 NeoForge Riverside instance in automatic repair, sign in to Codex locally and run the following in PowerShell 7 from the installed workspace.

```powershell
python -B tools/playtest/riverside_updates.py
./Enable-RiversideUpdates.ps1
```

The first command previews the published differences. The second registers and starts **Minecraft Workbench - Riverside gameplay updates** under the current Windows user. It checks at sign-in and every five minutes while signed in. A single run owns the watch lock. Use `./Enable-RiversideUpdates.ps1 -Disable` to disable future checks. A run already in progress can finish. The existing `%LOCALAPPDATA%\Riverside\Pause.txt` also pauses polling and blocks installation until removed.

## How delivery works

1. A batch of newer versions starts one local GPT-6.2 Sol agent at medium reasoning using Codex's workspace sandbox and approval review. The [agent procedure](../riverside-agent.md) calls for clean build receipts, a private export, an isolated protected Survival run, recipe and campaign checks, scoped review, and publication of the Riverside sources. The private archive stays on this PC.
2. After verification the agent submits `python -B workspace/tools/playtest/riverside_updates.py --queue BASE VERIFIED SURVIVAL` from the Minecraft root. The first two arguments are the previous and new Riverside commit hashes. The last is the successful trial directory next to its stage. Use the real Windows profile and LocalAppData. The handoff verifies both pinned dependencies, the published main commits, Full build hashes, the Riverside project job, the protected F6 and rejoin check, loaded recipes and every entry of a fresh private export. It rejects changes to other pins.
3. Workbench rechecks the queued release, registered instance and Windows client activity. A busy or unknown client leaves delivery queued. Under the shared per-profile lock it checks the installed jars and matching repair files, backs them up under `.playtest-builds`, and replaces only the approved versions. It verifies each SHA-512 against the private archive, receipt and repair copy. Settings and saved games stay in place. Failed writes roll back the batch. An intervening release returns to verification with the original installation base.
4. Check `%LOCALAPPDATA%\Riverside\gameplay-updates\status.json` for the latest check, `installed.json` for the last delivered hashes and jobs, and `agent-result.txt` for the agent's report. Pending delivery retries each check. Unsuccessful verification retains its attempt and retries after an hour, doubling up to a day. Inspect conflicts before retrying. Keep local Riverside main clean and aligned with GitHub. Keep earlier private archives for recovery.

Run `python -B -m unittest discover -s tests -p test_riverside_updates.py` in the installed workspace to exercise the handoff with temporary profiles.

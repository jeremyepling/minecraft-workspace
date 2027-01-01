# Minecraft context pilot

The coordinator keeps the current feature in [Workbench](workbench.md#features). The optional pilot takes a small local snapshot at each update, including the first remaining action, a decision or receipt reference, the checked-out revision and dirty status, and the latest matching parity and workflow IDs. Put job IDs and the limits of the result in `track --note`. Preserve outstanding steps with `--task` when replacing the list. A worker reports to the coordinator.

## Setup and rollback

Run these commands from the installed workspace. Python 3.11+ runs Workbench. The read-only report uses Node 24 for compressed local session archives.

```powershell
python -B tools/workbench.py context enable
python -B tools/workbench.py context status
```

Enable adds a marked block to the parent Minecraft project's `.codex/config.toml`. It keeps the model’s automatic compaction threshold, limits stored tool results to 4,000 tokens, and registers two local [Codex hooks](https://learn.chatgpt.com/docs/hooks). Existing hook or output settings require reconciliation before enable. Review and trust the exact project hooks in Codex using `/hooks` from the Minecraft root. Reopen sessions to pick up changed settings. An installed block alone does not show that hooks ran.

- `PreCompact` refreshes Git and evidence for a single matching open task. It never chooses between multiple tasks.
- `SessionStart` for compact or resume requests a fresh lookup. Only a fixed reminder enters developer context. Stored feature text remains data. The workspace guide also calls for the lookup when no reminder appears.
- Workbench keeps saving at tracked milestones even when hooks are unavailable. The pilot does not parse chat messages to infer decisions. A decision omitted from the feature may be lost across a handoff.

To stop the pilot, run `python -B tools/workbench.py context disable` and reopen affected sessions. This removes only the exact managed settings, stops reads and automatic checkpoint writes, and leaves prior evidence available. If the managed block changed, inspect it before retrying. A later enable starts a new measurement period.

## Resume

```powershell
python -B tools/workbench.py context resume
python -B tools/workbench.py context resume --mod hammer --branch feature/example
```

Only the current thread's open features qualify. For ambiguity, match the mod and branch to the request before selecting. A new coordinator uses the existing explicit feature transfer command. Completion retires the copy and reopening the branch starts a new lifetime. Records under `.workbench/context/tasks` use the first event of that lifetime. The live database wins over missing, changed or invalid files. Verify latest user instructions, worktree, changed files, active jobs, target and evidence. Dirty or missing checkouts and stale parity are unverified. Even a current snapshot cannot approve a launch, merge or release.

Flag concrete outcomes once per incident using `python -B tools/workbench.py context flag helped` when a specific saved fact prevented repeated work. The other choices are `wrong-task`, `lost-decision`, `duplicate` and `stale`. Use stale for a stale claim that affected work. A dirty checkout alone is normal. Keep the reason and receipt in the feature note. Avoid secrets, raw logs and transcripts.

## Daily evaluation

Run `node tools/context-report.cjs --since <ISO-start> --until <ISO-end>` with explicit UTC offsets and the retrospective's Eastern 3 AM boundaries. The end is exclusive. Without arguments it uses the rolling last 24 hours. This command does not edit sessions, reports, configuration or Workbench. Keep its aggregate results with the existing daily brief.

The report compares the 14 days before activation with the pilot to date and the current review interval clipped to activation. It uses local user sessions started in the Minecraft tree. It excludes automations, workers, automatic reviews and the invoking thread. Local history coverage and model mix can change. Tracked feature saves and reads from other workspaces can appear in event counts. Missing or malformed files, unavailable usage and missing hook delivery are evidence gaps. A day with no compaction cannot test automatic recovery.

- Compare uncached input and output per active turn, characters per text reply, replies of at least 10,000 characters, truncation markers, compactions per 1,000 requests and recorded compaction time. A turn crossing a boundary counts in each window where it has requests. Token totals describe traffic. They do not establish charges.
- Inspect the first recorded request after compaction for elapsed time and uncached input. These are proxies. They do not establish when useful work resumed. Repeats count exact commands in the same directory with identical output of at least 200 characters among the preceding 50 successful commands, sampled for ten commands after compaction.
- Compare actual hook events by match count, reads, ambiguous lookups, flags and evidence from jobs. `followedByRead` counts a reminder followed by a lookup in the same thread within ten minutes, at most once per reminder. Reads may come from a manual check or fallback. Do not count reminders as successful recoveries. Review false matches promptly and recommend pausing recovery on a confirmed wrong-task restore.
- Review after at least 20 comparable recoveries. Recommend keeping the pilot if continuity or efficiency improves without an increase in missed decisions, repeated work or stale claims. Recommend adjusting the output budget if smaller replies coincide with more truncation and rereads. Recommend rollback if harm persists. When evidence is thin or the workload changed, keep measuring and state the gap. Jeremy decides whether to keep or revert.

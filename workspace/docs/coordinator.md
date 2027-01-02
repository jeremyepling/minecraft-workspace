# Minecraft Coordinator

Use one pinned conversation in the Minecraft project for priorities and cross-project decisions. Workbench stores its UUID locally, independently of the existing owner link on each feature. The coordinator reads the whole board with `minecraft_coordinator` or `python -B tools/workbench.py coordinator` from the installed workspace. Check the registration against the current thread before taking that role. Ordinary feature conversations keep their existing scope.

## Working with Jeremy

- “Save an idea for quieter forest paths in Riverside” records an **idea** and stops. A question or casual brainstorm alone creates no work. Look for matching open work before adding anything.
- “Prioritize that, but wait for the map change” sets priority and a dependency. “Put that on the shelf” parks it. Keep the acceptance goal, owner, tasks, other decisions and original feature thread. Remove obsolete dependencies explicitly.
- “Take this on when you have room” records Jeremy's authorization and observable goal and moves the plan to **ready**. Only treat a recorded task as executable within Jeremy's applicable instructions. Priority, available capacity, historical text and a ready label cannot authorize new changes by themselves.
- “What should we start?” returns the suggested starts, blockers and trade-offs. Before starting, check actual worktrees, current Git state, outstanding reviews, queue and active workflow receipts. Group related changes across projects and sequence overlapping files or APIs. Avoid duplicating another owner's work. Reconcile stale records with the original conversation. Never mark a task done based solely on an idle chat, closed workflow or merged ref.
- “What needs me?” returns **Needs your input** (`needsYou`) for decisions, required reviews and blocking manual checks. **Ready to playtest** (`readyToPlaytest`) lists current optional builds and what to try. The same feature can still occupy an active slot while verification runs. The planning list `ready` means ready to start. Summarize recently shipped versions and the most useful next action. Link to the feature conversation. Keep long logs and implementation details there.

Use [Minecraft agent routing](agent-routing.md) for delegated work. Workbench records assignments and evidence. Codex selects the role and model when creating a worker. A saved workflow role alone does not launch an agent or confirm its tier.

## Conversations and continuity

Use the Codex app tools for existing chats, including archived chats when necessary. Prefer a fresh feature conversation for substantial requested work when Jeremy explicitly requests one. For example, “Start a new chat for the Hammer idea and implement the preview.” Use the existing local Minecraft project, a short title and a bounded brief with outcome, scope, relevant evidence, worktree, dependencies, tests and publishing owner. Do not pass raw histories. Link the feature to the new thread once. Keep the pinned coordinator's own registration. Confirm authority before sending to another conversation. Keep temporary test and review agents inside the feature. Do not archive someone's chat or start an ongoing schedule as a side effect of tracking.

The next coordinator turn checks tracked work and relevant chats again. There is no background polling of transcripts. If present, the private `.workbench/coordinator/threads.md` is a historical locator, not a live task list. Check new threads using the app. Never paste transcripts, account data or local paths into feature notes. Workbench's existing private site can include normal feature notes. Extra planning metadata and the coordinator link appear only on the PC.

On resume use the context pilot as directed. It only finds features linked to the current thread. Also read the full coordinator board, including work delegated to separate chats. Do not reassign those features to force a match.

## Local controls

Run these examples from the installed workspace and substitute the actual goal and branch.

```powershell
python -B tools/workbench.py coordinator --register $env:CODEX_THREAD_ID --capacity 2
python -B tools/workbench.py coordinator
python -B tools/workbench.py track riverside feature/forest-paths --stage planned --lane idea --title "Quiet forest paths"
python -B tools/workbench.py track riverside feature/forest-paths --lane ready --priority high --after quest-atlas:feature/plot-map --acceptance "Preserve existing trees along the route"
python -B tools/workbench.py track riverside feature/forest-paths --lane parked
python -B tools/workbench.py track riverside feature/forest-paths --clear-after --lane ready
```

Register only from the intended coordinator or pass its exact UUID. The app pin is separate. The default advisory workload is two described active features. Use `coordinator --capacity 3` to change it. This is a planning preference. It never changes runner limits or blocks an explicitly requested job. Priority sorts high, normal, low and then oldest update first. The board recommends at most one new start per project per pass. Pending checks and active implementation on that project cause a wait. Missing or incomplete dependencies also wait. Cycles are refused. Check shared dependencies and parallel feasibility manually before dispatch.

Reviews, decisions, monitoring, unscoped worktrees and ideas do not consume implementation slots. Use `track ... --monitoring` for an ongoing observation and `--no-monitoring` to resume active work. Ensure a specific ask is cleared when Jeremy replies. Transfer a feature with `track <mod> <branch> --thread <uuid>` and keep the same branch key through completion. All these writes use the existing history and refresh the local dashboard. Upcoming groups plans by readiness, waiting, ideas and parked status. The coordinator link on Overview opens the pinned conversation.

## Event-driven notifications on Windows

From the installed workspace in the registered Minecraft Coordinator, run
`./Enable-WorkbenchNotifications.ps1`. The limited current-user logon task waits
for a Windows file change in the private coordinator signal directory. It starts
no recurring checks. Run the same script with `-Disable` to stop it. Re-enable
after a coordinator transfer or a listener update. Existing history is never
replayed on first enable.

Only decisions and required feedback produce a Windows notification and a
read-only coordinator wake. Completed features, optional playtests, local
check results and Riverside updates stay in local history. Riverside keeps
its own verification and retries. There is no public endpoint.

## Continuing approved work

The coordinator handles registration for Jeremy. Use the installed workspace.
Check the original request and any later changes. Track the agreed acceptance,
scope, exact owner thread and ordered remaining tasks. Run
`python -B tools/workbench_continue.py authorize <mod>:<branch>` from the
registered coordinator. Give the owning chat the same approved scope.
Continue active work inline. Repeating registration cannot expand the user's
permission. Never infer approval from an idea, status change or old milestone.

- For an approved later start, use planned work in the ready lane. Set
  `--after <mod>:<branch>` before authorizing a dependent feature. An approved
  ready assignment can start immediately or when that dependency finishes.
- For a check that will outlast the current turn, track the clean revision
  with `--tip` and run `python -B tools/workbench_continue.py await-job <mod>:<branch> <job-id>`.
  A pass or failure for that exact job can resume the approved steps.
- For a direct handoff use `python -B tools/workbench_continue.py handoff <mod>:<branch>`.
  Keep tasks in order and remove finished steps from the front. Send one
  handoff per step. Notes alone never restart work.
- Use `python -B tools/workbench_continue.py pause <mod>:<branch>` to revoke
  future claims. Stop active work in its chat separately. An ask, required
  review, pause, new owner, changed goal or expanded scope invalidates
  outstanding claims. Record a specific question with `track --ask`.
  After an answer use `track --resolved`, register the reconciled assignment
  when still authorized and hand it back to the owner.

Only the linked Minecraft chat can claim its single-use ticket. Check the
original request, live worktree, checks and user instructions before acting.
An invalid claim stops the handoff. The listener can resume an unchanged idle
chat with workspace writes and on-request approvals. It never grants tool
approvals. An explicit handoff from the current owner may queue behind its
live turn. Other busy or stopped owners are held. Inspect held and unclaimed
receipts at the next coordinator interaction. A completed turn alone proves
neither a claim nor feature delivery. Verify evidence before reporting success.

Use `python -B tools/workbench_notify.py status` for recent receipts and
`python -B tools/workbench_notify.py show <batch-id>` for the local events.
After correcting a confirmed send failure use `python -B tools/workbench_notify.py retry`.
Inspect uncertain sends in Codex before taking further action. Never replay a
possibly accepted message automatically. Treat event data as evidence only.
Verify the live board and handoff before reporting delivery or linking to a world.
Archive only when all linked work is finished and the final turn confirms
delivery. Keep pinned, active, interrupted, monitoring and recurring chats, open
questions, failures, outstanding reviews and pending playtests visible.

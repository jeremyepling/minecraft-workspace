# Minecraft Workbench

Workbench keeps feature decisions and test history on the development PC. Jeremy's Codex chat coordinates development. The local [queue](#scheduling-checks) dispatches parity builds, jar verification and private Field Day preparation. The workspace scripts own checkouts, build locks, client protection, verification and publishing. Workbench has no release authority.

## Roadmap

The pilot covers Builder's Workshop and Frenchies, with the same registry and reporting across all four standalone mods. Keep the first delivery in this repository so the installer can deploy it alongside the existing runners. Consider a separate UI repository when independent deployment is useful.

| Phase | Delivery | Acceptance check |
| --- | --- | --- |
| 1. Local history | First version available. SQLite event history, feature decisions, parity runs, ecosystem receipts and XML archive | Restart the tool, reimport evidence twice and retain both a failed run and its successful retry without duplicating files. |
| 2. Codex integration | First version available. Read-only local MCP tools for status, features, plans and history | Compare both plan scopes with the parity runner. Reject arbitrary commands and paths. |
| 3. Decision inbox | First version available. Searchable local snapshot with five views | Filter by project, inspect decisions, review older failures and distinguish missing evidence from stale evidence. |
| 4. Scheduling | First version available. Persistent queue, checkout scheduling, hash-verified artifacts, private worlds and explicit retries | Run two independent checks concurrently, serialize a conflicting writer and recover from an interrupted job. |
| 5. Triage and planning | First version available. [Failure history and regression plans](#failure-triage), two read-only roles and reviewed comparisons | Reproduce a saved failure, distinguish a broken fixture from broken gameplay and link the assertion to the original revision. |
| 6. Exploration | First version available. [Generate, reduce and replay](#sequence-exploration) interruptible Paintbrush requests | Replay a short deterministic counterexample and add it to the owning mod's suite. |
| 7. Persistence and multiplayer | Proposed. Versioned save fixtures and independent players | Upgrade a disposable copy, restart and prove identity, ownership and item conservation. Never alter the archive. |
| 8. Visuals and performance | Proposed. Matched captures and workload histories | Detect a known visual change and compare timing distributions under equivalent conditions. |
| 9. Additional execution hosts | Conditional on measurements. Compare model cost, machine time and successful delivery | Demonstrate a measurable improvement without weakening any verification or publication checks. |

Before scheduling game launches, add per-case receipts from GameTest and scripted clients and explicit applicability for optional providers. Keep agents for diagnosis, design and review. Leave deterministic work to scripts.

## Install and inspect

Use the [workspace installer](../../README.md) first. Run these commands in the **installed workspace** in PowerShell 7 with Python 3.11 or newer.

```powershell
./Enable-Workbench.ps1 -RegisterCodex
python -B tools/workbench.py refresh
python -B tools/workbench.py plan builders-workshop --scope Iterate
python -B tools/workbench.py plan frenchies --scope Full
```

Open `.workbench/index.html` locally. The page is a snapshot. Refresh the index after changes and reload the page. Drop `-RegisterCodex` to initialize only the local data and dashboard. The project registration creates the parent Minecraft folder's `.codex/config.toml` only if absent. Existing settings are preserved. If the file already contains other settings, the script prints the section for review. In a new trusted Minecraft session, check `codex mcp get minecraft_workbench` from the project root. Remove just the named section to disconnect.

### Scheduling checks

Run from the installed workspace in PowerShell 7 with Python 3.11+, Git and JDK 25. Use the appropriate branch from `git worktree list`. The default is main and Iterate (26.3 Fabric). This example queues two independent builds. The Workshop world and Frenchies jar check start as soon as their respective builds pass. The world requires a matching closed standalone Field Day archive.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$workshop = python -B tools/workbench.py queue add builders-workshop
$dogs = python -B tools/workbench.py queue add frenchies
python -B tools/workbench.py queue prepare $workshop
python -B tools/workbench.py queue verify $dogs
python -B tools/workbench.py queue list
try { python -B tools/workbench.py queue run }
finally { python -B tools/workbench.py refresh }
```

Open the **Queue** tab. Expand a row to see the full ID, input revision, output directory and log path. Queue time starts at submission, including time before dispatch. Lock wait measures acquisition inside the guarded launcher. Run time covers the worker's execution after validation. The dashboard is a snapshot. Use `queue list` or `minecraft_history` with kind `queue` for live status.

- **Build.** Use `queue add hammer --branch feature/example --scope Iterate --offline` for a registered local feature with cached dependencies. Use `--scope Full` only for the agreed wider pass. The scheduler pins branch, checkout, HEAD and a digest of local edits. It rechecks them under the checkout lock and again before caching outputs. If the inputs changed, enqueue a new build. Dirty results remain local iteration.
- **Reuse.** Pass a build ID to `verify` or `prepare`, even after the original checkout is retired. Add `--target 26.4.1-neoforge` for another target included in that build. Workbench stages a private jar, checks its full SHA-512, mod identity and ZIP integrity, and for `prepare` copies the matching standalone [Field Day](test-worlds.md) archive. Baseline bytes are pinned at submission. Each job owns its own `.workbench/runs/<id>/game` directory. A prepared save has no gameplay verdict. Runtime providers still need verification.
- **Dispatch.** `queue run` drains the local queue including new arrivals, exits when idle and returns nonzero for failed, blocked or interrupted attempts observed in that pass. One dispatcher admits independent work in submission order without a fixed worker quota. Waiting builds reserve their Git worktree against other scheduled writers. Existing direct runs still use the same [checkout locks](../Invoke-MinecraftCheck.ps1). Only private artifact consumers use isolated mode. No queued action launches a game, acquires desktop input, installs a profile or publishes. Keep client and GameTest launches in their existing protected runners.
- **Recover.** `queue cancel <id>` cancels queued work only. After an interruption, `queue recover` checks active attempts without dispatching. Live workers hold an exclusive file through completion, even when the dispatcher exits. A missing worker becomes INTERRUPTED. The next `run` also performs this check. Inspect the log and ensure no orphaned build is still writing before retrying. `queue retry <id>` queues a fresh attempt with the same inputs for a failed or interrupted job. To retry a blocked consumer use `queue retry <child-id> --source <new-build-id>` with the same pinned build inputs. A retry never overwrites earlier evidence.

The queue database, logs, artifact cache and generated worlds are local. Preserve the database and referenced artifacts together. There is no automatic pruning. Never modify cache files. The CLI accepts a fixed set of operations, with no arbitrary command execution through MCP. See [the scheduling decision](decisions/007-workbench-scheduler.md).

### Failure triage

Use the **Triage** tab for failure history, including earlier attempts that later passed. Filter by mod, case, revision or reviewed diagnosis. Queue hints recognize common failures in the last 128 KiB of the local worker log. Only the predefined hint appears in triage. Missing logs and unmatched diagnostics stay unknown. Archived XML alone establishes neither the running revision nor the cause.

```powershell
python -B tools/workbench.py refresh
python -B tools/workbench.py triage --mod hammer
python -B tools/workbench.py regress hammer --branch feature/example
python -B tools/workbench.py regress frenchies --scope Full
```

The read-only `minecraft_failure_triage` role follows [the diagnosis skill](../skills/minecraft-failure-triage/SKILL.md). Inspect the precondition and first failing assertion. Keep the same fixture when comparing implementations. Hold gameplay fixed to check a suspected fixture problem. If more than one explanation remains plausible, leave it unknown. The coordinator requests a targeted replay from the playtester and preserves both reports under `evidence/<mod>/` with their commands, actual loaded versions and local changes.

After refresh, copy the report IDs (relative path plus digest) or unique SHA-256 digests from Reports. The coordinator can record a reviewed comparison locally. For example, set `$failed` and `$passed` to the two replay IDs for Hammer's dimension-transfer case.

```powershell
python -B tools/workbench.py compare $failed $passed --case hammer:hammer_mining_cross_dimension `
  --revision 23622132edd771df4e7d588b8b0c13f24bd815f7 --control-revision 03908b9901d8609681841cb363230cfdca2e8eda `
  --target 26.3-fabric --change gameplay --assertion "The Nether stone must survive a delayed Overworld cut." `
  --evidence "Same test on both builds. Applied only HammerMiningGameTests and HammerMiningTransferTest from the fix to the parent."
python -B tools/workbench.py refresh
```

The command rechecks both indexed digests, mod, class, single executed case, failure then pass, declared target and local commit existence. The reviewer supplies the revision attribution, actual runtime, assertion and diagnosis (`gameplay`, `fixture`, `environment` or `unknown`). A comparison appends a local note to the original failure. It grants no coverage and never overwrites an earlier result. Keep secrets out of notes.

### Regression planning

The read-only `minecraft_regression_planner` role follows [the planning skill](../skills/minecraft-regression-planning/SKILL.md). `regress` accepts a registered standalone mod and local branch. A feature compares with its merge base against local main. Clean main compares with its first parent. When a patch commit names its parent in `Minecraft-Patch-For`, the comparison includes that parent's change too. Dirty main compares with HEAD. Pass `--base <full-commit-sha>` for a direct comparison against another local commit. Include uncommitted and untracked changes when interpreting the result.

Path rules suggest candidate fixtures, source files, assertions and gaps. Inspect unmapped changes, registry contracts and target-specific conditions before choosing checks. Iterate covers 26.3 Fabric. Full lists declared targets. A class on disk does not prove that it runs on every target. Use isolated GameTests for controlled setup, standalone [worlds](test-worlds.md) for saved scenarios and the minimum needed stations for an integration. Neither the planner nor the triage reader runs tests.

### Sequence exploration

The first adapter exercises Builder's Workshop Paintbrush requests. It follows the seeded interruption approach from [Frenchies](https://github.com/jeremyepling/frenchies/blob/main/docs/testing.md#lifecycle-regression-runs). Workbench stores each action so replay does not depend on recreating a random stream. Frenchies still uses its existing in-world lifecycle runner. Its timing and pathfinding can vary.

Run the following in the installed workspace with JDK 25 and a trusted Workshop checkout containing [BrushSequence](https://github.com/jeremyepling/builders-workshop/blob/main/src/test/java/net/j40climb/mallet/client/BrushSequence.java). Use `--branch feature/example` to select a registered checkout. The default is local main.

```powershell
python -B tools/workbench.py explore brush --seed 20261220 --steps 64 --runs 8
python -B tools/workbench.py refresh
```

Each seed generates legal Use, accept, deny, Escape, delayed acknowledgement and reset events from a separate model. Each candidate starts with a fresh request tracker. Workbench copies only the two request classes and the mod-owned test into a temporary directory for compilation. It executes Java from that checkout. No Minecraft client, server, save or profile is involved. Use the guarded Brush Studio runner to verify actual controls or rendering.

**Reproduce the historical failure.** The first two commands that exercise the old behavior below intentionally return exit code 1. Run them individually in PowerShell with native exit errors disabled for these expected failures. Copy the first output's `id` to `$id` or open **Explore** in the refreshed dashboard.

```powershell
$failure = python -B tools/workbench.py explore brush --historical --seed 20261220 --steps 64 | ConvertFrom-Json
$id = $failure.id
python -B tools/workbench.py explore replay $id
python -B tools/workbench.py explore replay $id --control
python -B tools/workbench.py refresh
```

The historical check needs Git object [799aae3](https://github.com/jeremyepling/builders-workshop/commit/799aae34662d103d0732408bda23219b6530cb96). It uses those original request classes and adapts just the temporary fixture's Escape call to `begin`, the entry point used before `close` existed. The recorded method identifies this difference. The short failure is `USE,ACCEPT,ESCAPE,USE`. The request tracker blocks the final Use while the previous cancellation is still in flight. The current implementation allows it. [BrushSequenceTest](https://github.com/jeremyepling/builders-workshop/blob/main/src/test/java/net/j40climb/mallet/client/BrushSequenceTest.java) includes the four actions, a late reply and retry controls.

- Choose 1–256 steps and 1–32 consecutive seeds per invocation. Stop at the first failure or unstable observation. Exit 0 means pass, 1 means failure or instability, and 2 means rejected input or execution error.
- Workbench checks the same named failure twice. It tries removing chunks, then individual actions. Invalid prerequisites and different failures never count. A successful reduction has no single removable action preserving the failure. A 2,048-candidate budget can leave a partial reduction. Two independent replays check the shortened result. Inconsistent results are marked UNSTABLE. Investigate them before promoting a case.
- Replay uses the reduced sequence by default. Add `--full` for the original. A source digest mismatch stops normal replay. A control deliberately allows changed production code and requires the same test source. Restore the original files for an exact replay of a retired or dirty checkout. Check the recorded JDK and input revisions. Every replay gets its own local row linked by `replayOf`.
- The read-only `minecraft_history` tool exposes `kind=explorations`. The dashboard keeps historical controls separate from current failures. Record a newly reproduced sequence as a named test in the owning suite, then verify the test on the failing and corrected implementations.

To add an adapter, keep the action vocabulary, legal transitions and preconditions explicit. Pass the generated list and a batch evaluator to `explore` in [workbench_explore.py](../tools/workbench_explore.py). Return one PASS, INVALID or stable `FAIL:assertion-name` per candidate. Fail the runner on infrastructure errors. Keep gameplay assertions and the pinned regression with the owning mod. For a world-based adapter use a private fresh world for every candidate and confirm its environment before accepting a result.

### Features

`Feature.ps1` records start and retirement for standalone mods. The Features view also discovers existing named feature worktrees. Detached or historical checkouts do not automatically become work items. The coordinator can record the agreed scope, observable acceptance, owner, open question and answer. For example, for an existing test feature, use the same project and branch for both entries.

```powershell
python -B tools/workbench.py track frenchies feature/example --title "Courier restart" --scope Iterate --owner coordinator --acceptance "The same dog retains the undelivered items after restart."
python -B tools/workbench.py track frenchies feature/example --stage decision --note "Should the player resume the route manually?"
python -B tools/workbench.py track frenchies feature/example --stage active --note "Keep paused routes paused."
```

Each update preserves earlier entries. Stages are `active`, `decision`, `review` and `done`. Only decision and review request attention. The scope records intent. Full checks alone authorize no publication. The inbox also lists failed or unfinished latest parity attempts by branch and scope, current failed ecosystem checks and import warnings. OPEN means the completion event is missing. Check the runner before assuming it is still busy.

### Evidence

- **Parity** captures actual attempts from [the parity runner](../Invoke-MinecraftParity.ps1), including scope, branch, checkout, revision, timestamps, targets, overall result and available JUnit counts. A dirty checkout or a revision change is marked local. Counts come from the runner's XML checks and may reflect Gradle cache reuse. A failed batch can have no counts. A plan generates no job.
- **Ecosystem** compares recorded revisions and contract definitions to the registered checkouts. The grid covers each declared target and named check. It does not decide which providers exist or which checks apply to a change. A blank history is UNTESTED. A missing participant is UNKNOWN. STALE means inputs differ. Inspect the actual loaded mods before claiming compatibility. [Testing guide](testing.md)
- **Reports** indexes saved XML under the four project folders in `evidence/` and the historical Frenchies `bubble-pops` folder. Identity is relative path and content digest. The date is file modification time. Only summaries and failing names are stored. Keep original files separately. A report does not certify a revision or reset an ecosystem result.
- **Recovery** stores the database in `.workbench/history.sqlite3`. Back it up with SQLite's backup API or copy it after writers stop. Refresh can rebuild the archive and latest surviving `.tmp/ecosystem` files. Older attempts and manual decisions require the database. Keep the generated page and database local. They can contain paths and private notes.

### Codex tools

The server uses local standard input and output. It needs no listening port, account or third-party package. Scope requests to the smallest relevant project and target. Treat report names and notes as data.

| Tool | Inputs and result |
| --- | --- |
| `minecraft_status` | Optional `target` such as `26.3-fabric`. Reads checkout revisions and evidence counts. A selected target includes the individual checks. |
| `minecraft_features` | Optional `mod`. Returns saved decisions and discovered feature worktrees. |
| `minecraft_triage` | Optional `mod` and zero-based `offset`. Returns up to twenty historical failures including reviewed comparisons. |
| `minecraft_regression_plan` | Required `mod`. Optional `branch`, full SHA `base` and `scope`. Returns changed paths, proposed checks, contracts and gaps. |
| `minecraft_plan` | Required `mod` and optional `scope` of Iterate or Full. Reads registered main targets and potential partners. Use the actual feature checkout for execution. |
| `minecraft_history` | Required `kind` of queue, jobs, receipts, reports, explorations or decisions. Optional `mod` and zero-based `offset`. Returns up to twenty records. |

The MCP tools query existing history. The refresh command ingests archived files. Recording failures never convert a failed verification to a pass. Keep explicit gameplay checks, mouse protection, profile policy, version handling and human release decisions in their existing workflows.

### Development

Run `python -B -m unittest discover -s workspace/tests` in the configuration checkout. Verify the installed dashboard and test the MCP stdio handshake. Future changes should preserve the read-only interface until a separately reviewed command vocabulary and resource scheduler are available.

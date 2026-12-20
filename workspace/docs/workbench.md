# Minecraft Workbench

Workbench keeps feature decisions and test history on the development PC. Jeremy's Codex chat coordinates development. The workspace scripts own checkouts, build locks, client protection, verification and publishing. Workbench can plan work and display evidence. It has no release authority.

## Roadmap

The pilot covers Builder's Workshop and Frenchies, with the same registry and reporting across all four standalone mods. Keep the first delivery in this repository so the installer can deploy it alongside the existing runners. Consider a separate UI repository when independent deployment is useful.

| Phase | Delivery | Acceptance check |
| --- | --- | --- |
| 1. Local history | First version available. SQLite event history, feature decisions, parity runs, ecosystem receipts and XML archive | Restart the tool, reimport evidence twice and retain both a failed run and its successful retry without duplicating files. |
| 2. Codex integration | First version available. Read-only local MCP tools for status, features, plans and history | Compare both plan scopes with the parity runner. Reject arbitrary commands and paths. |
| 3. Decision inbox | First version available. Searchable local snapshot with five views | Filter by project, inspect decisions, review older failures and distinguish missing evidence from stale evidence. |
| 4. Scheduling | Proposed. Measure wait time, isolate immutable inputs and schedule around existing checkout and desktop locks | Run two independent checks concurrently, serialize a conflicting writer and recover from an interrupted job. |
| 5. Triage and planning | Proposed. Failure triage and regression planning roles | Reproduce a saved failure, distinguish a broken fixture from broken gameplay and link the assertion to the original revision. |
| 6. Exploration | Proposed. Generalize Frenchies' seeded interruptions and minimize failing sequences | Replay a short deterministic counterexample and add it to the owning mod's suite. |
| 7. Persistence and multiplayer | Proposed. Versioned save fixtures and independent players | Upgrade a disposable copy, restart and prove identity, ownership and item conservation. Never alter the archive. |
| 8. Visuals and performance | Proposed. Matched captures and workload histories | Detect a known visual change and compare timing distributions under equivalent conditions. |
| 9. Additional execution hosts | Conditional on measurements. Compare model cost, machine time and successful delivery | Demonstrate a measurable improvement without weakening any verification or publication checks. |

Next, collect actual time to first playable build, lock wait, retries and manual interventions. Add per-case receipts from GameTest and scripted clients, explicit applicability for optional providers, and handling for interrupted jobs before automating scheduling. Keep agents for diagnosis, design and review. Leave deterministic work to scripts.

## Install and inspect

Use the [workspace installer](../../README.md) first. Run these commands in the **installed workspace** in PowerShell 7 with Python 3.11 or newer.

```powershell
./Enable-Workbench.ps1 -RegisterCodex
python -B tools/workbench.py refresh
python -B tools/workbench.py plan builders-workshop --scope Iterate
python -B tools/workbench.py plan frenchies --scope Full
```

Open `.workbench/index.html` locally. The page is a snapshot. Refresh the index after changes and reload the page. Drop `-RegisterCodex` to initialize only the local data and dashboard. The project registration creates the parent Minecraft folder's `.codex/config.toml` only if absent. Existing settings are preserved. If the file already contains other settings, the script prints the section for review. In a new trusted Minecraft session, check `codex mcp get minecraft_workbench` from the project root. Remove just the named section to disconnect.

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
| `minecraft_plan` | Required `mod` and optional `scope` of Iterate or Full. Reads registered main targets and potential partners. Use the actual feature checkout for execution. |
| `minecraft_history` | Required `kind` of jobs, receipts, reports or decisions. Optional `mod` and zero-based `offset`. Returns up to twenty records. |

The MCP tools query existing history. The refresh command ingests archived files. Recording failures never convert a failed verification to a pass. Keep explicit gameplay checks, mouse protection, profile policy, version handling and human release decisions in their existing workflows.

### Development

Run `python -B -m unittest discover -s workspace/tests` in the configuration checkout. Verify the installed dashboard and test the MCP stdio handshake. Future changes should preserve the read-only interface until a separately reviewed command vocabulary and resource scheduler are available.

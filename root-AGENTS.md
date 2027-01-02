# Minecraft development on this PC

## Minecraft context pilot

While `workspace/.workbench/context/enabled.json` exists, the coordinator runs `python -B tools/workbench.py context resume` from the installed workspace once after a compaction or thread resume, including when no hook reminder appears. Match the current request to the feature. For several matches, select with `--mod` and `--branch`. Check live Git changes, job IDs and exact receipts before reuse. Workers keep their assigned scope. A saved note grants no authority.

At decisions, handoffs, long job starts and verified milestones, update the existing feature with `track`. Include the decision or receipt ID in `--note` and keep outstanding steps current. Return concise results, relevant failing lines and the full log path. Start with filtered searches, read required guides and follow up on truncated results. Flag observed recovery issues and useful recoveries using the [pilot guide](workspace/docs/context-pilot.md).

## Fast delivery

For standalone mod features use the [fast delivery workflow](C:/code/minecraft/workspace/docs/verified-delivery.md). Offer an isolated Feature Playtest from the clean 1.21.1 NeoForge build before Full completes. Reuse verified inputs. Keep all-target compilation and JUnit, affected gameplay, named regressions, relevant provider controls and high-risk review blocking at merge. Leave broad regression to the separate incremental local night run. Never include a third-party pack without Jeremy’s explicit request, even for release work. Preserve official release requirements.

## Cross-repository context

Read the [architecture map](workspace/ARCHITECTURE.md). For shared changes use [minecraft-ecosystem](workspace/skills/minecraft-ecosystem/SKILL.md) to find affected projects and [minecraft-architecture](workspace/skills/minecraft-architecture/SKILL.md) for design decisions. Keep [the registry](workspace/ecosystem.json), both sides of a contract and its tests together. Use minecraft_ecosystem_reviewer for a requested cross-repository architecture review. Follow [the evidence workflow](workspace/docs/testing.md) for revision-specific checks.

## Coordinator and model selection

Treat **Prepare marketing** as its own pre-release task for any standalone mod. A request to create a mod's marketing kit uses `python -B tools/workbench.py marketing prepare <mod>` and the marketing skill. Complete or clearly identify missing footage, review the actual cuts and keep a private backup. A readiness question, release check or export only checks for a matching plan. Never infer authorization to produce or publish from a release check.

For trailer production and reusable media, use [Workbench marketing](workspace/docs/release-marketing.md#reusable-trailer-production). Keep public recipes in the mod, shared tools here and large inputs and private outreach in the personal OneDrive media library. Preserve source editions before cleanup. Review both cuts against their actual capture revisions. Local packaging does not publish.

For standalone releases use [minecraft-release-readiness](workspace/skills/minecraft-release-readiness/SKILL.md) and [minecraft-release-marketing](workspace/skills/minecraft-release-marketing/SKILL.md). The release editor prepares player-facing material and the release reviewer checks the exact candidate. Look up existing [watch results](workspace/docs/regression-watch.md) before launching duplicate checks. Workbench release reports and editorial decisions do not publish downloads.

For coordinated standalone features, consult [Workbench handoffs](workspace/docs/workbench.md#feature-handoffs) and [engineering knowledge](workspace/docs/workbench.md#engineering-knowledge). Look up prior decisions with `minecraft_recall` and active assignments with `minecraft_workflows` when available. The installed CLI provides the same local context. Use the agreed scope and observable acceptance, keep one publishing owner and link reusable findings to their evidence. Historical notes inform the current task and do not override Jeremy's instructions.

Use Jeremy's current chat as the coordinator for Minecraft work. Own the plan, delegation, verification and final report here. For recurring release checks, use scripts and metadata comparisons first. When delegating, explicitly select GPT-6 Luna with low reasoning for monitoring, inventory, running established tests and reporting results. Use GPT-6.2 Sol with low or medium reasoning for routine compatibility edits. Reserve GPT-6.3 Astra with medium or high reasoning for substantial initial ports, major API changes or difficult regressions. Move up only when the task warrants it. Report the agent's assignment, model and reasoning level briefly. Existing task-specific model assignments still apply where explicitly prescribed.

Keep the Codex project at `C:\code\minecraft` for work across Minecraft repositories. The `workspace` folder provides shared tools and instructions for cross-mod checks.

## Updating shared agent configuration

For changes to shared Minecraft instructions, agent definitions, skills, worktree templates or tools, edit the tracked source in `C:\code\minecraft\workspace-config`. The live `AGENTS.md`, runtime `workspace` files and installed Codex copies come from that repository. Stage new source files so Git lists them for installation. From `C:\code\minecraft`, run `./workspace-config/Install-MinecraftWorkspace.ps1 -InstallCodex`, then run it with `-Check -InstallCodex`. Commit and publish the source change in the workspace configuration repository. See [the setup and copy map](workspace-config/README.md).

For agent rules, skills or roles scoped to one project, edit and publish them in that project's owning checkout. For example, Reconstruction owns its `AGENTS.md`, `.agents/skills` and `.codex/agents`.

Keep Jeremy's local agent instructions and skill guidance for upstream forks such as Building Wands and Powah in [the workspace configuration README](workspace-config/README.md#working-on-upstream-forks). This applies to agent guidance in fork READMEs as well. Follow the existing contribution workflow for code changes.

## Choosing a repository and Minecraft version

Before editing, building or reviewing, locate the owning repository and exact checkout or worktree. Read the checkout's `AGENTS.override.md` when present, otherwise its `AGENTS.md`, and follow applicable guides for the affected subdirectory. Read [the workspace guide](workspace/AGENTS.md) when using shared tools. Give delegated agents the checkout path and the guides they need. Run repository commands from the owning checkout.

Use the [Minecraft Toolkit workflow](workspace/skills/minecraft-toolkit/SKILL.md) for shared build-time modules, pins and generated classes. `minecraft-toolkit` owns reusable Java. [Block & Brush](https://github.com/jeremyepling/block-and-brush) uses the tagline “An artisan’s toolkit for Minecraft”. Keep `builders-workshop` as the local folder and Workbench key and `block_and_brush` as the mod ID. Block & Brush owns the Mallet, Paintbrush, structural editing and history. Keep all four consumers independently installable.

Frenchie gameplay, models, equipment and couriers belong in `frenchies`. Hammer tools and mining belong in `hammer`. FloraFauna core keeps its own gameplay and optional integration with these companions. Start by checking the owning repository's current README and Gradle targets. Frenchies, Hammer, Block & Brush and FloraFauna core build 1.21.1, 26.1.2, 26.3 and 26.4.1 from `main` with Stonecutter. Keep only the latest fully released patch per modern Minecraft line in builds. Preserve the legacy 1.21.1 pin. Follow minecraft-release-maintenance for the one-month cleanup. Keep gameplay and UI shared across targets. Use target-specific code and resources for Minecraft, loader or provider compatibility.

Older FloraFauna branches, including `1.21.11`, predate the split. Use them as historical references. If a request combines a current standalone feature with a pre-split repository or version, flag the discrepancy and establish the intended destination before editing. An explicitly confirmed historical backport can use its historical branch.

## Minecraft Coordinator

Use the [coordinator guide](workspace/docs/coordinator.md) for the pinned Minecraft Coordinator, cross-project planning and saved ideas. The registered coordinator checks the whole board via `minecraft_coordinator` or `python -B tools/workbench.py coordinator` from the installed workspace at intake and resume, even with zero pilot matches. Keep the individual feature conversation as its owner. Save proposed work without launching it. Rank only authorized, ready ideas against dependencies and available attention. Reconcile with live evidence before acting.

## Keep Workbench current across conversations

For Hammer, Block & Brush, Frenchies, FloraFauna, Brine (`brine`), Riverside (`riverside`), Quest Atlas (`quest-atlas`), Modpack Toolkit (`modpack-toolkit`), Minecraft Toolkit (`minecraft-toolkit`), Building Wands (`wands`) and Workbench (`minecraft-workspace`), the coordinating chat records work when Jeremy asks for a concrete change, agrees to a goal or wants an idea saved for later. A question, brainstorm or hypothetical alone creates no work. Check `minecraft_features` and reuse the matching mod and branch across follow-ups. Use the installed workspace's [feature commands](workspace/docs/workbench.md#features). Workers report to the coordinator instead of creating duplicate items.

- Before a checkout exists, use `python -B tools/workbench.py track <mod> feature/<slug> --stage planned --title <short name> --acceptance <observable goal> --task <next step>`. Repeat `--task` for each remaining step. Use that slug when starting the feature. Recording a plan grants no authority to implement or publish it.
- At start and meaningful changes, keep the goal, agreed scope, owner, remaining tasks and latest result current. Before handing back to Jeremy, set `--ask` to the exact decision, playtest or review he needs to make. Use decision or review for work waiting on him. Keep internal agent checks out of his list. On his answer use `--resolved --note <outcome>`, update remaining tasks or use `--clear-tasks`. Keep finished work in `done` with a short result. Never infer completion from a passing check or closed workflow alone.
- Run tracking commands from the installed workspace. They update the dashboard. If refresh fails, retry `python -B tools/workbench.py refresh`. Keep local notes concise and omit private chat transcripts.
- Start tracking from the coordinating chat so Workbench links the feature to its Codex conversation. When another chat takes over coordination, use `track <mod> <branch> --thread $env:CODEX_THREAD_ID` from the new coordinator. Workers and incidental checks keep the existing link.

Full workflow submissions use parallel scheduling by default. Inspect pending work before a shared drain. Prefer dispatching only the assigned submissions. Use [parallel checks](workspace/docs/workbench-pilot.md) across these projects. Track Riverside as a Modrinth modpack and Workbench as shared tooling, including its dashboard. See [dashboard delivery](workspace/docs/dashboard.md) before changing the UI or hosting service. Use their own Git checkout and test workflows. The standalone parity, release and patch steps do not apply to either project.

## Choosing the scope of a change

For the four standalone mods, carry the agreed scope across follow-ups and include it in worker briefs. An explicit experiment or preview stays on the feature branch with focused 1.21.1 NeoForge checks. A completed change destined for main requires the full port and verification pass. A test or comparison alone authorizes no release. If both outcomes are plausible, the coordinator asks once, “Should I keep iterating on 1.21.1 NeoForge or port this across all supported versions and both loaders for release?” Continue shared implementation and focused checks while awaiting the answer. Defer wider runs and publication until the scope is clear.

## Clarifying player-facing choices

Use the current request, Jeremy's latest applicable answer, and the existing behavior to resolve routine details. If two plausible interpretations would give the player materially different experiences, the coordinator asks one short question about what the player would see or do. Give concrete alternatives and a recommendation when evidence favors one. Workers send the decision to the coordinator once. Share the answer with affected workers as an acceptance check and keep independent work moving.

- **Controls.** For a new or redesigned gesture, clarify the event that commits an action if it is ambiguous. In the Hammer wheel discussion, identifying a radial menu still left open whether clicking each wedge commits immediately or releasing the key commits the hovered wedge. For an edit to the existing wheels, use Hammer's documented gesture unless the request changes it.
- **Progression.** When redesigning a player's first encounter, clarify any consequential prerequisite left open by the request. For example, should finding the plant and using its drop advance the player immediately, or should a later milestone unlock that step? When Jeremy asks how often something already appears, measure the current behavior first. Ask about the desired frequency only when choosing a tuning target.

## GitHub publishing

For shipped changes use [merge and gameplay evidence](workspace/docs/verified-delivery.md). Preview affected gameplay targets before testing. Pin each named gameplay attempt around its protected run and let Workbench verify its recorded evidence. For production use the [reviewed tag workflow](workspace/docs/release-binding.md).

Use [the merge policy](workspace/docs/verified-delivery.md) for routine, substantial and release checks. Workflow verification is automatic from passing receipts. Treat ownership hints as advice. Require independent review for high-risk work, significant ports and release preparation. Escalate sensitive changes the planner misses. Keep actual failures blocking. Use the smallest test that proves the change and report any missing optional fixtures. On an advanced base, integrate cleanly in the feature checkout and recheck changed inputs before fast-forwarding. Stop on conflicts and preserve local edits.

For standalone features use [Workbench integration checks](workspace/docs/workbench.md#change-driven-integration-checks). Use the full four-mod matrix for explicit requests and release preparation. Ordinary features run only relevant shared scenarios in isolated worktrees. Full feature submission and the local merge helper run only affected suites for committed mod and official dependency changes. Resolve failures and verify current evidence before merging. Use the merge helper even for dependency-only changes. Keep the nightly retrospective read-only.

Jeremy grants standing approval to push and merge verified changes in every Minecraft repository he owns under `github.com/jeremyepling`, including Brine, Minecraft Toolkit, his forks and any current or future repository without a project-specific rule. Apply this by default without asking for approval. Verify ownership using the push or merge destination or the pull request's base repository. Only external repositories require Jeremy's explicit approval before pushing, merging or opening a pull request (including a draft), even when the source branch is in his fork.

For completed updates, commit the scoped changes and run the applicable checks. Publishing a separate feature branch is optional. Push one when requested or needed for an upstream contribution or shared review. Merge into the project's designated integration branch, using the default branch when no special target is specified. Push the merge and verify the remote revision before reporting completion. Follow project-specific checks and delivery steps. Leave unrelated branches alone. Explicit requests to pause for review, keep a branch separate or work locally take precedence. Report a failed push and the local commit so the work remains recoverable.

- For Block & Brush, Hammer, Frenchies and FloraFauna core, merge into `main` after focused local checks and the required cross-version and integration checks.
- For Workbench changes in `workspace-config`, merge into `main`, install and check the live copies, push and verify the remote revision.
- For coordinated Riverside, Modpack Toolkit and Quest Atlas changes, verify Riverside against both exact tool revisions before merging. Verify the scheduled Riverside repair when its behavior changes.
- For Building Wands installed-profile changes, use the `playtest` workflow below.

After the version checks for a standalone mod, run `./Build-PlaytestMod.ps1 builders-workshop -MergeFrom feature/example` from the installed workspace with the actual mod and branch. This fast-forwards clean main, increments the patch locally for shipped changes and builds 1.21.1 NeoForge. Integration Preview reconciles the verified archive after publication. Push main with the patch in the same push, then verify the remote. For a retry after the merge, omit `-MergeFrom`. Relay an optional wider-test reminder once when printed. That reminder covers additional gameplay suites beyond the checks required for the changed feature. After a successful requested multi-version gameplay pass, run `python -B ../../workspace/tools/versioning/bump_patch.py --record-wide-check` from the mod's main checkout.

Keep GitHub Actions enabled. Use local checks for daytime delivery and verify the pushed SHA on the remote. Leave hosted CI polling, investigation and alerts to the existing 3 AM read-only review. Never wait on Actions. Report local failures immediately. Report the actual build version delivered. See [version workflow](workspace/docs/release-management.md).

The coordinator assigns one publishing owner per branch. Read-only reviews and playtests hand their findings and evidence to that owner. When multiple agents share a branch, the publishing owner pushes the combined work after the contributors finish.

Use public visibility for Minecraft repositories synced to Jeremy's account. Follow each project's existing workflow for merging into its default branch.

## Parallel features

- Start independent features, reviews and checks in parallel as soon as their inputs are ready. The workspace sets no worker or job quota. Give each editable feature its own named worktree, branch, target version and acceptance check. Read-only reviewers can share a checkout. Coordinate edits to the same files and Git operations that update the same checkout or ref.
- From the workspace folder, run `.\Feature.ps1 Start hammer dash-charges` to create `hammer\worktrees\dash-charges` on `feature/dash-charges`. Start Hammer and Frenchies features from `main` and keep all supported Stonecutter targets in the same worktree. The default base is the branch in the mod's main checkout. Powah uses 26.1 as its default branch.
- To work on an existing branch, use its registered checkout from `git worktree list`. Use the feature helper for new work. It creates a fresh branch from the selected local base. Update the stable checkout first when the task requires current upstream.
- To see which work is in a checkout, local commits or a pull request, run `.\Get-MinecraftStatus.ps1` from the workspace. Use `Get-Help .\Get-MinecraftStatus.ps1 -Detailed` for filters and offline use.
- After publishing a merge and finishing the worker's assignment, run `.\Feature.ps1 Retire hammer dash-charges` from the workspace. Use `-Base` for an alternate merge target and `-Branch` for a nonstandard source name when its checkout is already gone. Retirement preserves ignored outputs and saves, verifies the merge, and removes the local and published work branches from Jeremy's repositories. It verifies squash and rebase merges against the merged GitHub PR and its exact source tip. For a manual squash, compare the landed diff before deleting the source. Apply the same cleanup to direct merges, and preserve active work, release branches and historical version refs.

- For disk maintenance use [Workbench retention](workspace/docs/workbench.md#disk-retention). Preview with `python -B tools/workbench.py disk` from the installed workspace. The first retirement due each week trims recognized build products in retired archives. Keep active checkouts, mixed scratch folders, saves and evidence out of automatic deletion. Use `.workbench-keep` in an archived checkout to retain all its outputs.

- For closed standalone test servers follow [runtime library recovery](workspace/docs/workbench.md#standalone-test-server-storage). Never clear read-only flags or overwrite shared runtime JARs. Restore private files before editing a compacted server, or test a fresh private copy.

## Checks on one PC

For Frenchies, Hammer, Block & Brush and FloraFauna, follow the [Field Day test world workflow](workspace/docs/test-worlds.md). For manual and save-based scripted tests, prefer a fresh copy of the matching closed baseline. Check the exact Minecraft version, loader and providers actually loaded. Build missing targets from the shared recipe and owning mod's adapter with [the shared runner](workspace/tools/playtest/field_day.py). Never automatically upgrade or downgrade a save. Keep generated worlds out of Git. Update the recipe and its checks when behavior changes. Continue using isolated GameTests for cases that need controlled setup.

Building Wands uses Jeremy’s long-lived `playtest` branch at `wands/worktrees/playtest` for installed profiles. Start upstream contributions from their intended upstream base and keep each feature on its own branch. After verification, push the feature to Jeremy’s fork. For a completed gameplay change intended for Jeremy’s packs, merge the tested feature into `playtest`, check the combined revision, push `origin/playtest` and verify the remote SHA. Preserve feature branches needed for upstream review. Keep `playtest` out of upstream PRs and branch retirement. Incorporate upstream releases into `playtest` when refreshing the integration branch. See the [Wands workflow](workspace-config/README.md#working-on-upstream-forks).

A Gradle `build` on Wands `playtest` or on `main` for FloraFauna, Hammer, Frenchies or Block & Brush requests Integration Preview upkeep after success. Run `workspace/Build-PlaytestMod.ps1 all` or supply one mod name for packaging alone. Use 1.21.1 NeoForge for standalone main and feature builds. Request all installed profiles explicitly with `-AllProfiles`. Integration Preview uses verified main builds, published Brine and Building Wands from playtest. Use Feature Playtest for isolated reviews and Practice Worlds for main exercises. Never install feature jars into shared profiles. Only verified pack updates go to Riverside. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies, Block & Brush and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build.

- Use **1.21.1 NeoForge** for fast integration. Run a focused test or use `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Iterate` for a single-target build. Every standalone mod feature, control, UI change and fix must ship on every supported Minecraft version and both loaders. Keep behavior and regression cases shared. Isolate API, data format and optional provider differences in adapters. Before merging a feature, run `./Invoke-MinecraftParity.ps1 -Checkout <feature-checkout> -Scope Full` from the workspace for each affected mod. Verify the changed gameplay path on applicable targets and report missing fixtures separately. A successful build alone does not verify gameplay.
- For an eligible standalone gameplay review, use [the Workbench handoff](workspace/docs/dashboard.md#hand-off-a-gameplay-review) with the passing clean parity job, final gameplay ask and matching Field Day input. The coordinator owns the final handoff unless assigned to a specific agent. Rerun it for each updated revision. Report ready after it verifies the Feature Playtest link. If the link is absent or stale, report the blocker and next step. For other manual packaging use the [playtest profile workflow](workspace/skills/minecraft-playtest-profile/SKILL.md) and report the verified destinations. Use `-PskipPlaytestSync` for disposable automated checks. Use the interactive pack refresh for pins, loaders, settings or requested `.mrpack` exports.

- Keep the game window closed by default. Use the smallest check that can verify the requested result, such as a build, JUnit test, saved evidence or a headless dedicated-server GameTest. Open Minecraft only for a result that requires a game window or when Jeremy requests a visible session. Use the Windows mouse or keyboard only for steps that require real desktop input.
- Submit independent Gradle builds, JUnit, headless GameTests and scripted clients through the installed `workspace\Invoke-MinecraftCheck.ps1`. Only modpack runs reserve memory. Ordinary checks have no RAM or Windows commit minimum beyond any active pack reservation. List each checkout the launch can write, including source-built companions. Use separate worktrees for overlapping outputs. Keep read-only work moving.
- Run third-party modpack tests only on Jeremy’s explicit request, including during release preparation. Never schedule them. Pass -ThirdPartyPackRequested only for that request. Keep every version of third-party test packs indefinitely, including archives, installed clients, servers and dependencies. Test a disposable copy of the exact local version. Report missing inputs and skip that check. Never automatically download, update, replace or delete packs. Only during release prep compare official stable release metadata to local versions and report differences. Add a new version alongside older ones only on Jeremy's explicit request. See [test pack retention](workspace/docs/workbench.md#third-party-test-packs).
- For every modpack test, including disposable scripts, follow [Workbench memory planning](workspace/docs/workbench.md#modpack-memory). Research the official release before deciding support. Record the manifest, sources, client and server heaps in the tracked configuration. Use `-Modpack <original-client-zip> -PackMode client|server|pair`. Reserve a whole pair before starting either JVM. Keep one pack scenario per reservation, close it gracefully and wait for its processes. Never bypass a memory wait by launching Java directly.
- Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running. Use `-Kind ScriptedClient` for runs that handle input and capture inside Minecraft. Give each run its own game directory, save, logs and server ports. With immutable inputs and private outputs, a prebuilt or otherwise fully isolated run can share a checkout with another run by passing `-IsolatedRun`. A unique save alone does not isolate a Gradle launch that regenerates shared files.
- Reserve `-Kind Client` only for the part that needs the Windows mouse, keyboard, foreground focus or desktop capture. The desktop lock also applies with `-IsolatedRun`. In-game clicks and framebuffer screenshots do not use it. Keep all other launches off the interactive desktop. Check the guard message in each scripted client log.
- Silence all audio in Codex test clients that are hidden, offscreen, minimized or in the background. Use ScriptedClient for unattended captures and verify `Minecraft playtest: all sound muted` in the log. A focused visible test can play effects with music off. Leave personal profiles and Windows audio settings unchanged.
- Keep steps ordered when one consumes another's output, such as datagen followed by its consumer, or reopening a world after saving. Leave unrelated work running. If resource exhaustion actually occurs, reduce the affected workload or reschedule it. Leave Gradle's shared dependency-cache locks enabled; an isolated cache can unblock a conflicting toolchain.
- During iteration use JUnit for logic and a filtered headless GameTest for world behavior. Use a client scenario when the required result depends on client controls, rendering or client save/rejoin. Give each scenario its own disposable save and dedicated servers distinct ports. Run the required cross-version checks before merging. Reserve unrelated gameplay suites for explicit requests.

```powershell
cd C:\code\minecraft\workspace
.\Invoke-MinecraftCheck.ps1 -Kind Build -Checkout ..\hammer\main -Run {
    .\gradlew.bat :1.21.1-neoforge:test --tests '*HammerConfigTest'
}
.\Invoke-ModSet.ps1 -Target 1.21.1 -Loader neoforge -Task assembleDevMods
```

Invoke-ModSet uses FloraFauna, Hammer, Frenchies and Block & Brush for the chosen version. Override CoreDir, HammerDir, WorkshopDir or FrenchiesDir to exercise feature checkouts. Wands and Powah run with their own supported game versions and loaders. For direct Gradle or IDE launches, coordinate access to any shared outputs or foreground input they use.

## Contributions to upstream mods

When implementing or reviewing Wands, Powah or a related fix in a companion mod for upstream, use the personal `minecraft-upstream-contribution` skill. Read the contribution and build guides in the assigned worktree. Give the reviewer the owning repository, actual upstream base and requested behavior.


## Actions that outlive the initiating event

Use [minecraft-state-lifecycle](workspace/skills/minecraft-state-lifecycle/SKILL.md) when a location, selection, entity, payment or delayed action survives across events. State what should expire, travel or persist. For a regression involving persistent state, multiplayer, payment, delayed input or irreversible world changes, coordinate one exchange between `minecraft_mod_reviewer` and `minecraft_scenario_author`. The reviewer identifies a plausible false pass, the author names the assertion that would fail, and the reviewer checks for a shortcut masking the bug. Keep one verification owner and let unrelated checks run. Keep read-only requests read-only.

## Reviews and playtests

Use independent test worlds by default. Select only the test areas needed for the scenario, even with companion jars loaded. Reserve combined layouts for explicit integration checks. See [world selection](workspace/docs/test-worlds.md#standalone-and-combined-saves).

For failure diagnosis use [minecraft-failure-triage](workspace/skills/minecraft-failure-triage/SKILL.md). For regression test selection use [minecraft-regression-planning](workspace/skills/minecraft-regression-planning/SKILL.md). The read-only roles `minecraft_failure_triage` and `minecraft_regression_planner` can investigate evidence and plan checks. Keep execution with the assigned playtester and publication with the branch owner.

For a requested code review of a workspace mod or an upstream companion fix, delegate to `minecraft_mod_reviewer` with `minecraft-mod-review` and the upstream skill when applicable. Supply the checkout, intended base or whole-mod scope, target version and requested feature order. Let the reviewer finish before presenting findings. Make changes after review when the user requests implementation.

For requested playtesting or implementation work that needs gameplay verification, delegate to `minecraft_playtester` with `minecraft-mod-playtest`. Give it the feature checkout(s), expected result and available fixture. Specify headless by default and identify any acceptance check that genuinely requires a game window or desktop input. For a third-party integration or compatibility matrix, include `minecraft-mod-compatibility` and the reported builds. Use the evidence helper in the playtest skill before sharing a capture from a temporary worktree. A worker can run its own focused unit test during iteration. Use one owner for each check and reuse its evidence.

## Version ports, scenarios, item transfers and content registration

- For a requested cross-version port, backport or feature parity comparison, delegate to `minecraft_version_porter` with `minecraft-version-parity`. Supply the source revision or change, destination checkout and target, acceptance case and whether the task is comparison or implementation.
- When a gameplay check needs a new or repaired repeatable scenario, delegate fixture, assertion and runner edits to `minecraft_scenario_author` with `minecraft-scenario-authoring`. Supply the feature checkout, regression and closest existing case. Coordinate test-file ownership with the feature or port owner. Hand the author's case to `minecraft_playtester` for gameplay verification. Existing scenarios can go directly to the playtester.
- For implementation, review or playtesting involving item ownership across a transfer, recovery, craft or undo, use `minecraft-item-custody`. Include the skill in the assigned review or test brief when loss, duplication, remainders or component preservation are at issue.
- For FloraFauna content registration and resource wiring, use `minecraft-content-registration`. Supply the content ID or intended block, item or entity and the affected targets.

Use `minecraft-model-iteration` for new or revised Minecraft models and textures, including blocks, entities, equipment, tools, outfit and carrier fit, and hand edits in Blockbench. Start with a simple vanilla-style silhouette, close-fitting layers and painted details. When the simple version loses a meaningful feature, show the tradeoff and ask Jeremy before adding extra relief.

## Image-to-Minecraft projects

Read the [Image Reconstruction agent guide](minecraft-image-reconstruction/AGENTS.md) for the visible-only product scope and experiment, benchmark and reporting workflow. This applies to the main checkout, sibling experiment worktrees and work in other Minecraft projects that uses reconstruction. Use `git -C minecraft-image-reconstruction worktree list` to locate a registered checkout and read its guide for branch-specific details.

The shared Minecraft skills are under `workspace/skills`. If a role is unavailable in the current chat, use the matching skill directly and identify who performed the work. For Wands and Powah contributions, apply the upstream-contribution instructions above alongside the relevant specialty.

## brine test pack releases

brine is the fifth independently owned test-profile mod. Its `brine` Workbench key maps to `brine` and its client mod ID is `brine`. Keep its dedicated building lab distinct from the pack client. See [the Brine handoff](workspace/docs/brine.md). Track its agreed features through Workbench. For a shipped pack change use a Full workflow and `./Build-PlaytestMod.ps1 brine -MergeFrom feature/example` to advance pack-client/version.txt and verify main on both loaders across all four lines. Push verified main and check Brine sync. Riverside uses the same verified promotion and idle installer for all five local mods. Keep the Windows listener and automatic updates for other enrolled packs. Preserve the upstream Wands workflow and the four gameplay mods' parity and release checks.

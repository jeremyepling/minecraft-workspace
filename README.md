# Minecraft workspace configuration

## Campaign projects

For [automatic Riverside gameplay updates](workspace/docs/decisions/015-riverside-updates.md), run `./Enable-RiversideUpdates.ps1` from the installed workspace. This separate per-user task checks GitHub for new gameplay versions and starts a local Codex verification agent only for pending updates.

[Workbench](workspace/docs/workbench-pilot.md#pack-development) registers [Riverside](https://github.com/jeremyepling/riverside), [Modpack Toolkit](https://github.com/jeremyepling/modpack-toolkit), [Quest Atlas](https://github.com/jeremyepling/quest-atlas) and [Brine](https://github.com/jeremyepling/brine). Riverside owns the content. Modpack Toolkit generates the FTB book and shared quest records. The guide renders those records, and Brine connects the running game. Workbench tests the exact compiler and renderer commits in the pack's toolchain manifest. The existing Minecraft Toolkit remains a separate Java library.

[Standalone release readiness](workspace/docs/release-readiness.md) combines [dependency tracking](workspace/docs/dependency-watch.md), [automatic regression checks](workspace/docs/regression-watch.md) and [release marketing](workspace/docs/release-marketing.md). The [release editor](workspace/agents/minecraft_release_editor.toml) drafts player-facing copy and the [release reviewer](workspace/agents/minecraft_release_reviewer.toml) checks evidence and remaining gaps.

The [Workbench coverage view and save checks](workspace/docs/workbench.md#save-and-multiplayer-checks) track the four standalone mods separately. Each run reopens a private save and preserves its evidence.

Workbench now supports [multiplayer restarts](workspace/docs/workbench.md#save-and-multiplayer-checks), [visual and timing comparisons](workspace/docs/workbench.md#visual-and-performance-comparisons), [feature handoffs](workspace/docs/workbench.md#feature-handoffs) and [engineering knowledge](workspace/docs/workbench.md#engineering-knowledge) across local chats.

[Workbench sequence exploration](workspace/docs/workbench.md#sequence-exploration) exercises interrupted Paintbrush requests, Hammer gestures, Frenchies pickup retries and FloraFauna transfer rollback. [Two-player GameTests](workspace/docs/workbench.md#two-player-gametests) check conflicts and player isolation in a running server.

[Minecraft Workbench and roadmap](workspace/docs/workbench.md) covers the [local scheduler](workspace/docs/workbench.md#scheduling-checks), feature inbox, check history, dashboard and read-only Codex tools.

Use [failure triage and regression planning](workspace/docs/workbench.md#failure-triage) to investigate failed cases and choose focused checks. [Practice Worlds](workspace/docs/test-worlds.md) builds independent worlds from a shared recipe with separate selections for loaded mods and test areas.

## Cross-repository context

Read the [architecture map](workspace/ARCHITECTURE.md). For shared changes use [minecraft-ecosystem](workspace/skills/minecraft-ecosystem/SKILL.md) to find affected projects and [minecraft-architecture](workspace/skills/minecraft-architecture/SKILL.md) for design decisions. Keep [the registry](workspace/ecosystem.json), both sides of a contract and its tests together. Use minecraft_ecosystem_reviewer for a requested cross-repository architecture review. Follow [the evidence workflow](workspace/docs/testing.md) for revision-specific checks.

This repository versions the shared guides, PowerShell commands, agent definitions, skills, and palette tooling used across Jeremy's Minecraft checkouts. Keep the Codex project open at the parent Minecraft folder so a single chat can coordinate changes across repositories.

`workspace-config` is the Git checkout. The installer puts the live top-level guide in the parent Minecraft folder and the scripts and shared guides in the sibling `workspace` folder. The runtime workspace can also hold disposable builds and checkouts. Open the parent folder in Codex, then read the guide in the exact feature checkout for its branch-specific rules.

## Set up or restore the workspace

From the Minecraft folder, clone the configuration repository next to `workspace` and the mod directories. Run the installer after cloning, pulling a configuration update, or editing the tracked configuration.

```powershell
git clone https://github.com/jeremyepling/minecraft-workspace.git workspace-config
./workspace-config/Install-MinecraftWorkspace.ps1 -InstallCodex
./workspace-config/Install-MinecraftWorkspace.ps1 -Check -InstallCodex
```

## Iteration and release checks

Use [the scope guide](workspace/docs/testing.md#choosing-a-check) to keep design iterations on 1.21.1 NeoForge and complete a full port before merging. The [parity runner](workspace/Invoke-MinecraftParity.ps1) accepts `-Scope Iterate` or `-Scope Full` and defaults to Full. Add `-Plan` to list the tasks without starting Gradle.

## Shared Java modules

[Minecraft Toolkit](https://github.com/jeremyepling/minecraft-toolkit) owns gesture timing, radial geometry and stack transfer code. Keep its checkout at `minecraft-toolkit/main`. A normal consumer build compiles its own pinned snapshot. The workspace tools coordinate changes across repositories.

From the installed `workspace` folder, run `./Sync-MinecraftToolkit.ps1` to check all four main checkouts without changing pins. Use `-Checkout` for feature paths, `-ToolkitDir` to select a toolkit worktree and `-CheckJars` after building each target. See the [toolkit skill](workspace/skills/minecraft-toolkit/SKILL.md) for updates and testing.

## Mouse-free playtests

Keep Jeremy's mouse free during automated tests. Start with headless checks. For rendering, use `workspace/Invoke-MinecraftCheck.ps1 -Kind ScriptedClient` with in-game input and framebuffer capture. A visible check uses `-Kind Client` with capture still disabled. Only add `-RequireMouseCapture` for the specific step that needs real mouse capture. If protected rendering fails, use an isolated display or report the gap. Never retry with capture merely to get a test running.

The installer uses a JDK with Java 17 compilation support and the Gradle cache's SHA-256-checked ASM 9.9.1 jar. It builds a local test-only Java agent under `workspace/.tools/mouse` and installs `minecraft-playtest-input.init.gradle` in the user Gradle home. The init script covers direct world, delivery, husk and Create capture test launchers in this workspace. The shared launcher passes the guard to child JVMs for the duration of a client check. Hidden clients mute every Minecraft sound category and route OpenAL Soft to its silent output. Visible test clients mute music and suppress the OpenAL listener while minimized or unfocused, including sounds already playing. The guard restores the previous listener gain on focus and leaves saved volume settings alone. Normal Modrinth play and published mods are unaffected.

The guard protects GLFW clients and the SDL3 clients used since 26.3. It blocks native mouse grabs, relative mode, pointer warping, fullscreen changes and focus requests. Scripted clients render in hidden windows. Check each client log for `Minecraft playtest: mouse capture blocked, window hidden`. A visible client can still render without locking the mouse. For controls that specifically need real capture, use `-Kind Client -RequireMouseCapture` for that step only. Do not run unprotected scripted clients when installation or rendering fails.

Run `./workspace/tests/Test-PlaytestInput.ps1` in the configuration checkout to exercise both protected modes and the exception against a simulated window API. The test also verifies cached LWJGL bindings without opening windows.

## Installed playtest builds

Follow [Main patch and local builds](workspace/docs/release-management.md) to verify automatic version commits before packaging and to refresh local exports.

Use **1.21.1 NeoForge** for everyday testing, including Wands and the Brine pack client. Use [Integration Preview](workspace/docs/decisions/017-integration-preview.md) and enable automatic upkeep with `./Enable-IntegrationPreview.ps1` in the installed workspace. Keep Feature Playtest and Practice Worlds separate. Only the verified pack updater delivers gameplay changes to Riverside. Use `-AllProfiles` to include the other installed targets. Match enabled jars by mod ID. Use `<modid>-<minecraft>-<loader>-<version>.jar` for Hammer, Frenchies, Block & Brush and FloraFauna in profiles and exports. Keep the exact upstream build filename for Building Wands. Verify one enabled jar per ID and check its SHA-512 against the build.

## Where to edit

- **Shared Minecraft instructions** live in `root-AGENTS.md`. Shared workspace instructions live in `workspace/AGENTS.md`.
- **Shared agent definitions and skills** live in `workspace/agents/` and `workspace/skills/`. The worktree instruction template is `workspace/checkout-guide.txt`.
- **Shared scripts and utilities** live under `workspace/`.
- **Project-specific guides, skills and agents** live in the owning repository. For example, Image Reconstruction keeps its guide, `.agents/skills` and `.codex/agents` with its own code.

For shared changes, edit this checkout and stage any new files before installing. Run the install and check commands above, then commit and push the source changes to GitHub. If a live copy already has an intentional edit, carry that edit into the tracked source before reinstalling. Open a new Codex session to pick up updated startup instructions.

The [workspace publishing rules](root-AGENTS.md#github-publishing) authorize pushes and merges of verified changes in every Jeremy-owned Minecraft repository by default, including forks. Check the destination owner. An external push, merge or pull request requires Jeremy's explicit approval.

For Workbench updates, merge the tested feature into `main`, install and check the live copies, then push and verify `main`. Honor explicit requests to pause or keep a change on a branch.

## What the installer copies

| Tracked source in this repo | Installed destination |
| --- | --- |
| `root-AGENTS.md` | `<Minecraft folder>/AGENTS.md` |
| Files under `workspace/` | The same paths under the live `workspace/` folder |
| `workspace/agents/` and `workspace/skills/` with `-InstallCodex` | Also installed under `<Codex home>/agents/` and `<Codex home>/skills/` |
| `workspace/tools/playtest/playtest-sync.init.gradle` with `-InstallCodex` | Also installed under `<Gradle user home>/init.d/minecraft-playtest-sync.init.gradle` for automatic build-to-profile updates |

Codex home defaults to `CODEX_HOME` when set and otherwise to `~/.codex`. Pass `-CodexHome <path>` to install into a different Codex home. If installing from a feature worktree, pass `-MinecraftRoot <path>` explicitly.

- `-List -InstallCodex` lists every managed source and destination.
- `-WhatIf -InstallCodex` previews which copies would change.
- `-Check -InstallCodex` reports missing or different managed files and exits with an error when it finds drift.

The installer manages tracked paths and leaves other local files alone. Global personal Codex preferences, credentials, generated builds, caches, saves, and evidence stay outside this repository.

See [Minecraft agent routing](workspace/docs/agent-routing.md) for the eleven specialist roles, generic worker settings and local discovery checks.

## Choose a shared Minecraft skill

| Skill | Use it for |
| --- | --- |
| [Algorithm benchmark](workspace/skills/minecraft-algorithm-benchmark/SKILL.md) | Run or reproduce a measured reconstruction accuracy or runtime comparison. |
| [Content registration](workspace/skills/minecraft-content-registration/SKILL.md) | Trace FloraFauna block, item, or entity registration and resources across targets. |
| [Item custody](workspace/skills/minecraft-item-custody/SKILL.md) | Check item counts, ownership, components, and remainders through transfer, crafting, recovery, or undo. |
| [Mod compatibility](workspace/skills/minecraft-mod-compatibility/SKILL.md) | Verify an interaction on specified Minecraft, loader, and provider releases. |
| [Mod playtest](workspace/skills/minecraft-mod-playtest/SKILL.md) | Verify gameplay using the smallest headless or scripted check that can establish the result. |
| [Mod review](workspace/skills/minecraft-mod-review/SKILL.md) | Review gameplay, progression, or integration changes for regressions. |
| [Release readiness](workspace/skills/minecraft-release-readiness/SKILL.md) | Inspect a pinned standalone release and its open checks. |
| [Release marketing](workspace/skills/minecraft-release-marketing/SKILL.md) | Prepare README, release copy, gameplay clips and guide updates. |
| [Model iteration](workspace/skills/minecraft-model-iteration/SKILL.md) | Fit Minecraft models, choose painted or raised details, apply Blockbench edits and compare gameplay views. |
| [Playtest profile](workspace/skills/minecraft-playtest-profile/SKILL.md) | Package and verify local builds in Integration Preview and other installed profiles. Manage settings and refresh versioned pack exports. |
| [Release maintenance](workspace/skills/minecraft-release-maintenance/SKILL.md) | Verify version coverage and releases for the four standalone mods. |
| [State lifecycle](workspace/skills/minecraft-state-lifecycle/SKILL.md) | Test a retained action across travel, interruption, owner changes and reloads. |
| [Scenario authoring](workspace/skills/minecraft-scenario-authoring/SKILL.md) | Build or repair a repeatable GameTest, multiplayer, or scripted client fixture. |
| [Upstream contribution](workspace/skills/minecraft-upstream-contribution/SKILL.md) | Prepare or review a focused upstream contribution in the actual target branch. |
| [Version parity](workspace/skills/minecraft-version-parity/SKILL.md) | Port or compare feature behavior and regression coverage across versions or loaders. |
| [Wands deep playtest](workspace/skills/minecraft-wands-deep-playtest/SKILL.md) | Run a comprehensive Wands gameplay and compatibility matrix when explicitly requested. |

The shared roles are [mod reviewer](workspace/agents/minecraft_mod_reviewer.toml) for read-only review, [playtester](workspace/agents/minecraft_playtester.toml) for gameplay verification, [scenario author](workspace/agents/minecraft_scenario_author.toml) for repeatable fixtures, and [version porter](workspace/agents/minecraft_version_porter.toml) for ports and parity comparisons.

## Project-specific workflows

Jeremy's own project READMEs explain which skills apply and where to find their definitions.

[FloraFauna](https://github.com/jeremyepling/florafauna/blob/main/README.md) · [Hammer](https://github.com/jeremyepling/hammer/blob/main/README.md) · [Frenchies](https://github.com/jeremyepling/frenchies/blob/main/README.md) · [Block & Brush](https://github.com/jeremyepling/block-and-brush) · [Image Reconstruction](https://github.com/jeremyepling/minecraft-image-reconstruction/blob/main/README.md) · [Reconstruction Review](https://github.com/jeremyepling/minecraft-reconstruction-review/blob/main/README.md) · [brine](https://github.com/jeremyepling/brine/blob/main/README.md)

### Working on upstream forks

Keep Jeremy's agent instructions and skill guidance for upstream forks in this workspace repository. For code contributions, start with the actual target branch's build and contribution guides and use the [upstream contribution skill](workspace/skills/minecraft-upstream-contribution/SKILL.md).

- **Building Wands profile publishing.** Use `wands/worktrees/playtest` on Jeremy’s `origin/playtest` for the combined build. On a new PC, fetch Jeremy’s fork and run `git -C wands/main worktree add --track -b playtest ../worktrees/playtest origin/playtest` if the local branch is missing. Keep upstream fixes on independent branches based on their upstream target. Push verified fixes to Jeremy’s fork, then merge the requested completed work into playtest. Resolve conflicts and run relevant checks with `-PskipPlaytestSync` before publishing the combined branch. Verify the remote SHA and run `./workspace/Build-PlaytestMod.ps1 wands`. Keep upstream PR branches available after local integration. Merging into playtest does not mean an upstream PR has landed. Use upstream release merges to refresh playtest and follow Jeremy’s permission rules for upstream submissions.
- **Building Wands.** When Jeremy assigns implementation to Neon, have Neon edit directly in the checkout of the active Building Wands feature branch. The coordinator verifies and publishes the changes. Use separate candidates when Jeremy explicitly requests an independent model comparison. Use [item custody](workspace/skills/minecraft-item-custody/SKILL.md) for material accounting, copy and paste, recovery, or undo. Use [mod compatibility](workspace/skills/minecraft-mod-compatibility/SKILL.md) for claim-provider and cross-mod checks. Use [Wands deep playtest](workspace/skills/minecraft-wands-deep-playtest/SKILL.md) when Jeremy requests a full gameplay and compatibility matrix.
  - Use `feature/chalk-extrude` for Chalk, colored guides, and Extrude behavior, including their shared targeting and rendering fixes. Build and test this branch on its own.
  - Keep `feature/paintbrush` stacked on `feature/chalk-extrude`. Use the upper branch for Paintbrush, Palette, pigment atlases, and integrations that specifically depend on the Paintbrush. For a change that spans both, commit and verify the lower part on `feature/chalk-extrude`, update the upper branch from that dependency, then commit and verify the Paintbrush or Palette part there.
- **Powah.** Use [item custody](workspace/skills/minecraft-item-custody/SKILL.md) for Energizing Orb recipes and interrupted batches. Use [mod compatibility](workspace/skills/minecraft-mod-compatibility/SKILL.md) for cables, energy transfer, and interactions with particular machines or providers.

## Hosted Gradle dependency failures

Frenchies pins the [reusable build workflow](.github/workflows/ci.yml) by commit. Its [build driver](ci/build.py) streams Gradle output and allows two retries, after 15 and 45 seconds, when Maven Central returns HTTP 429 during configuration classpath resolution before task execution. Once a task starts, the command's failure is final. Server and client test processes are never retried by the driver. Run `python -B -m unittest discover -s ci` to verify the retry boundaries.

## Recover a release workstation

[Restore the tools and private marketing library](workspace/docs/release-recovery.md) on a fresh machine. Use [Prepare marketing](workspace/docs/release-marketing.md#prepare-marketing) separately from a release check.

## Private dashboard

The [owner-only dashboard](workspace/docs/dashboard.md) built from this repository shows project connections in Map. Workbench reads the committed Riverside pins, queue results and available GitHub check records. Installation evidence compares the 1.21.1 NeoForge jar to the checked artifact when both are available. A passing build alone does not prove deployment or gameplay.

From the installed workspace run `python -B tools/workbench_site.py --status` to compare both the hosted snapshot and the deployed dashboard build with this PC. The scheduled sync watches queue changes and rechecks deployment every five minutes. Keep credentials in Windows Credential Manager and the site restricted to its owner.

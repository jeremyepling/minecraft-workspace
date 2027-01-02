# Merge and gameplay evidence

## Hosted checks

Keep Actions enabled. Use local checks for daytime decisions, verify remote SHAs after publication and report local failures immediately. Leave CI polling, investigation and alerts to the existing 3 AM read-only review. Never start a per-push watcher. Retain hosted failure evidence for release checks. A cached failure still blocks its candidate until superseded by a successful observation.

## Early Feature Playtest

Submit a clean Full workflow. For a manual gameplay review, give its submission ID to the handoff before dispatching Full. The handoff runs only the protected 1.21.1 NeoForge dependency, verifies the archive and isolated Field Day link, and records the action and expected result. The explicit queue ID form still works for a clean Iterate run.

```powershell
$submission = python -B tools/workbench.py workflow submit $flow.id | ConvertFrom-Json
python -B tools/workbench_playtest.py handoff $submission.id --exercise hut --ask 'Place the roof and check the outline.'
python -B tools/workbench.py queue parallel $submission.id --run
```

Give a short exercise and expected result. The default handoff is optional. Use `--required` only when work depends on Jeremy’s manual approval. Do not create a separate review request for an automatic preview. If Full was already reused, use its exact clean queue ID when available. Keep the review on its feature branch. A queued or running dependent Full build leaves the preview usable. A failure or different JAR expires it. Handoff alone grants no merge or release approval. Recheck the final link when the feature changes.

## Choose checks by risk

| Change | Evidence before merging |
| --- | --- |
| Routine | Run the relevant unit or project checks. Documentation needs no game launch. Shipped standalone changes still compile and run JUnit on every supported target. Translations need no gameplay trial. A pure helper listed in `workbench_policy.PURE` requires its named suite on every target. |
| Substantial | Add focused gameplay and the affected provider or companion checks. Ordinary shared gameplay starts on 1.21.1 NeoForge. Registered regressions retain their named coverage on both legacy loaders and any additional affected targets. Loader-specific code and version adapters cover the runtimes they affect. Sensitive standalone changes require an independent review and gameplay across affected targets. |
| Release | Use the [release checks](release-readiness.md), including the full compatibility matrix, exact candidate, archived packages and independent review. A development merge cannot authorize a release. |

Review changes involving save migrations, transfers, payment, networking, irreversible world edits or broad ports. Workbench flags known operations and broad production changes. Exercise judgment about any missed by the planner. An ownership suggestion is advisory. Document a useful decision when appropriate. A recorded blocker must be resolved.

### Version fixes and known failures

Run `python -B tools/workbench.py gameplay preview <mod> --branch feature/<name>` before testing. A Full feature submission also records `plan.mergeRequirements`. The merge helper recalculates the requirements on the combined diff.

- For a version-specific fix, name the affected game version in the commit message. Workbench scans the whole range, changed source hints and Stonecutter branches on both sides of an edit. A version alone adds both loaders. To request a specific runtime, use a commit trailer such as `Minecraft-Targets: 1.21.1-neoforge, 26.4.1`. Unsupported trailer values block planning. Requirements are additive. Check `versionTargets` and the final `gameplayTargets` in the preview.
- Require an independent review of item conversion, refunds, rollback and recovery, including indirect calls. The detector covers known paths and helper names. When introducing a new operation, register its trigger and test it on addition and removal.
- The preview checks literal Stonecutter replacements in both committed trees, even when only a caller changes. It samples each matching version boundary on both loaders. The Dash rule also requires the original 26.3 landing and 26.4.x movement callback. Keep using `Minecraft-Targets` for dynamic replacements, indirect dependencies or additional known failures.
- The [regression list](../tools/workbench_regressions.py) binds changed production classes to exact unit methods or gameplay scenarios. Extend the list alongside the owning mod's regression test after fixing a bug. A clean Full run records each required JUnit method on every target. A missing, skipped or failed method blocks the merge. Request a fresh Full build if an older receipt lacks method evidence.
- For each `gameplayCases` entry, use the listed scenario name with the protected begin and finish commands below. Run Frenchies `delivery` through destination selection and confirmation on both legacy loaders, and `adventureswim` through the four-paw dive. Hammer `adaptive-progress-and-saved-stack` covers both `hammer_adaptive_mining_progress` and `hammer_adaptive_saved_stack`. Run `hammer_progression_enchantments` as `progression-enchantments` for the grindstone check. A different scenario on the same target cannot replace a listed case.

For Riverside, Quest Atlas, Modpack Toolkit, Minecraft Toolkit and Wands use the [project checks](workbench-pilot.md) and preserve exact tool pins. Brine keeps its client and host checks. The offline Python runner reports skipped cases with reasons beginning `optional fixture: ` separately. A skipped essential test, empty suite, failed check or missing required runtime remains a blocker.

For FloraFauna's `dash-safe-landing`, run `florafauna:dash_safe_landing` on the selected targets. Check that a delayed takeoff protects the first landing and the next ordinary fall still hurts.

## What the merge helper checks

Use a clean committed feature. Publishing the feature ref is optional. A Full submission or the standalone merge preflight integrates an advanced clean local base in the feature checkout after checking for conflicts. Refresh local main from the verified remote before starting. Conflicts require resolution before testing. Recheck the combined revision and any new gameplay requirements. Main advances by fast-forward only after the current checks pass. Push and verify the integrated target.

The helper checks affected integrations and the latest clean Full results, including verified package names and SHA-512 records. Keep archived JARs for reuse where available. A missing archived copy does not block an ordinary merge with verified hashes. Damaged copies block the check. Release and package consumers still require actual files.

Standalone builds, gameplay and development integrations can reuse evidence across documentation, guide media and workflow YAML edits on recent first-parent history. Development integration reuse checks each participant, runner, provider and scenario, verifies archived evidence, and retains the original revisions. The release matrix still requires exact revisions. A clean workflow Iterate job with matching build inputs and intact archive can supply the first Full dependency. Parallel builds still compare pinned toolchain and runner inputs. Recheck integrations and reevaluate against the new base. A newer failed or unfinished check cannot be hidden by an older pass.

## Before a feature check

From the installed workspace, preview the required targets without dispatching.
The preview covers parity and gameplay. The integration planner covers providers
and companion mods.

```powershell
python -B tools/workbench.py gameplay preview hammer --branch feature/example
python -B tools/workbench.py integration-change hammer --branch feature/example
python -B tools/workbench.py fixtures --mod hammer --target 1.21.1-neoforge
```

For each applicable target, start a check on the committed tip before launching
the named case. Keep the original checkout clean. Use the installed protected
launcher for the test itself. If a scenario fails, record the failure even when
a previous attempt passed. Use the same scenario name on a retry.

```powershell
$case = python -B tools/workbench.py gameplay begin hammer --branch feature/example --target 1.21.1-neoforge --scenario cross-dimension --owner minecraft_playtester | ConvertFrom-Json
# Run the approved case in its private world via Invoke-MinecraftCheck.ps1.
# Check the process exit, loaded versions, assertion and final result first.
python -B tools/workbench.py gameplay finish $case.id pass --evidence $freshLog --marker $exactSuccessLine
# On failure, use this instead of reporting a pass.
# python -B tools/workbench.py gameplay finish $case.id fail --note 'First failed assertion and log location'
```

Supply the fresh GameTest XML with the exact test name as marker. The named
case must pass once without skips, errors or failures. A filtered single-test
log needs the named selector followed by one successful final summary. The
legacy Dash runner can use its explicit landing completion line. Workbench
checks the archive again at merge. For `mail-power` use
`frenchies:mailbox_offline_delivery`. For `air-placement` capture the pinned
Circle radius increase, completed Air placement and final Brush Studio pass in order.

The success line must identify the named observation. A generic launcher return
is insufficient. For genuine manual observations add `--manual` at begin,
then supply the fresh capture and an observation via `--note` at finish.
Workbench stores a local copy by digest. The latest attempt of each started case
must have an intact passing record. The reviewer checks that the scenarios and
assertions actually cover the changed behavior. File timestamps and markers
cannot establish reviewer identity or complete test coverage by themselves.

For a Full workflow, Workbench evaluates the latest evidence automatically. A passing check needs no separate verification report. Use a review report for sensitive changes and a blocked report for an outstanding problem. Inspect `workflow show` for gaps. The merge helper rechecks evidence before advancing main. Release review remains independent.

## Parallel trials

Use `workflow submit <flow-id>` for [parallel project checks](workbench-pilot.md).
Use `queue parallel <submission-id>` to inspect a plan
and add `--run` to execute it. Supply multiple submission IDs to run independent
checkouts together. Keep the same checkout exclusive and retain pack, input and
memory safeguards. Inspect the original failure and its diagnostic before
requesting a retry. Record time to first feedback and to handoff separately.

Use the [production binding guide](release-binding.md) before preparing a
protected release tag. Keep Brine's pack-client geometry, loader and sync checks
separate from lab verification. Keep Riverside manifests and role-specific
launch evidence separate from the standalone release matrix.

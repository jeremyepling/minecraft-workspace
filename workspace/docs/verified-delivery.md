# Merge and gameplay evidence

The merge helper rechecks current integrations on the feature tip. For changes
that ship, it also checks the latest clean Full parity receipt, every declared
target and the archived package names, embedded identities, versions and
SHA-512 values. Direct Full runs and queue builds both archive their JARs.
An older direct run without an archive needs one new Full check. A newer failed
or unfinished run invalidates an earlier pass. Documentation and workflow-only
edits do not require a gameplay run. Test changes still need their own focused
verification. A build-only change cannot approve gameplay.

## Before a feature check

From the installed workspace, preview the required targets without dispatching.
The preview covers parity and gameplay. The integration planner covers providers
and companion mods.

```powershell
python -B tools/workbench.py gameplay preview hammer --branch feature/example
python -B tools/workbench.py integration-change hammer --branch feature/example
python -B tools/workbench.py fixtures --mod hammer --target 26.3-fabric
```

For each applicable target, start a check on the committed tip before launching
the named case. Keep the original checkout clean. Use the installed protected
launcher for the test itself. If a scenario fails, record the failure even when
a previous attempt passed. Use the same scenario name on a retry.

```powershell
$case = python -B tools/workbench.py gameplay begin hammer --branch feature/example --target 26.3-fabric --scenario cross-dimension --owner minecraft_playtester | ConvertFrom-Json
# Run the approved case in its private world via Invoke-MinecraftCheck.ps1.
# Check the process exit, loaded versions, assertion and final result first.
python -B tools/workbench.py gameplay finish $case.id pass --evidence $freshLog --marker $exactSuccessLine
# On failure, use this instead of reporting a pass.
# python -B tools/workbench.py gameplay finish $case.id fail --note 'First failed assertion and log location'
```

The success line must identify the named observation. A generic launcher return
is insufficient. For genuine manual observations add `--manual` at begin,
then supply the fresh capture and an observation via `--note` at finish.
Workbench stores a local copy by digest. The latest attempt of each started case
must have an intact passing record. The reviewer checks that the scenarios and
assertions actually cover the changed behavior. File timestamps and markers
cannot establish reviewer identity or complete test coverage by themselves.

Finish the usual review and verification reports. For a coordinated Full
feature the verify report links the parity and gameplay IDs automatically.
A changed receipt requires another verification report. The merge helper
rechecks those links before advancing main. No report publishes a release.

## Parallel trials

On Block & Brush or Frenchies, `workflow submit <flow-id> --pilot` opts into
the dependency scheduler. Use `queue pilot <submission-id>` to inspect a plan
and add `--run` to execute it. Supply multiple submission IDs to run independent
checkouts together. Keep the same checkout exclusive and retain pack, input and
memory safeguards. Inspect the original failure and its diagnostic before
requesting a retry. Record time to first feedback and to handoff separately.

Use the [production binding guide](release-binding.md) before preparing a
protected release tag. Keep Brine's pack-client geometry, loader and sync checks
separate from lab verification. Keep Riverside manifests and role-specific
launch evidence separate from the standalone release matrix.

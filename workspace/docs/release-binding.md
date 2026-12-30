# Bind a production release to Workbench approval

The release maintainer attests a READY snapshot when creating the protected
annotated tag. Protect creation, updates and deletion of `v*` tags and require
a production environment reviewer. Keep the production workflow pinned by full
commit and use the repository's `.github/mod-publishing.json`. The version is
the sole dispatch input. Prereleases use their existing workflow.

## Offline rehearsal

From the workspace configuration checkout, run
`python -B -m unittest discover -s publishing -v`. The rehearsal creates a
temporary checkout, produces the public record, makes a local annotated tag
and runs the plan without contacting GitHub or the registries. Negative cases
cover a changed review, different tag, lightweight tag, runner drift, policy
drift and a replacement JAR accompanied by updated CI metadata.

## Prepare an approved release

After reviewing the exact clean mod revision and all current gates, run the
[readiness export](release-readiness.md) from the installed workspace.
Substitute the selected mod for Hammer. This command never creates a tag.

```powershell
$report = python -B tools/workbench.py release --mod hammer --strict --export | ConvertFrom-Json
if ($LASTEXITCODE -or !$report.ready) { throw 'Resolve the current release findings first.' }
$item = $report.items[0]
Get-Content -LiteralPath $item.productionTag
```

Only a fresh READY review produces `production-tag.json`. The compact record
contains public project identity, exact commit, version, status of each gate,
empty blocked and pending lists, production workflow pin, input digests and
per-target JAR names and SHA-512 values. Keep `readiness.json`, drafts, paths,
logs, reviewer identities and notes private.

Only when authorized to create a release tag, annotate the exact reviewed
commit using this file without adding any other text. For Hammer the following
commands create and verify a local tag. They do not push or publish.

```powershell
$tag = "v$($item.version)"
git -C ../hammer/main tag -a $tag -F $item.productionTag $item.revision
if ($LASTEXITCODE) { throw 'Tag creation failed.' }
python -B tools/workbench.py release --mod hammer --strict --verify-tag
```

Do not move an existing public release tag. If the local verification fails,
stop before pushing. The protected tag is a snapshot of the decision. GitHub
cannot see later local test failures or revoked decisions. Before approving
the production environment, run the verification command again and compare
`verifiedTagObject` with the tag object in the job summary. Withhold approval
if the local checks or object comparison fail.

## What the workflow enforces

The plan reconstructs the entire canonical record from the pinned workflow,
the candidate checkout, current runner inputs and the bytes of every built
JAR. The approval job checks the same fields again before any upload. Both
jobs compare the remote annotated object and the peeled commit. The approved
job also requires the exact object ID passed from the plan. The workflow
fails closed on missing evidence or any mismatch, including a rebuild with
different bytes. Investigate reproducibility before creating the next candidate.

The workflow pin comes from the candidate's production caller. Unrelated
Workbench history or line-ending changes don't change the runner identity.
When a relevant runner or policy changes, update the pin and reverify the
candidate before tagging. Production approval remains a separate human
decision. No local command grants publication permission.

# Promote a sequence regression

Run the [sequence explorer](workbench.md#sequence-exploration) from the installed workspace. Keep the original failure ID. Replay it on the same clean sources and save the failing replay ID. After committing the fix, run the control on that branch with the same JDK and unchanged Java assertion fixture. A reproduced failure exits 1. Use the reduced replay for both commands.

```powershell
python -B tools/workbench.py explore replay $failure --branch $brokenBranch
python -B tools/workbench.py explore replay $failure --branch $fixedBranch --control
python -B tools/workbench.py explore promote $failure --replay $replay --control $control --checkout C:\code\minecraft\workspace-config
```

Supply the three printed IDs as strings. Point `--checkout` at the workspace-config source checkout where the change belongs. Promotion reads local exploration receipts and updates only [regressions.json](../tools/sequences/regressions.json). Review the diff, stage the file and follow the workspace installer and publication workflow. Repeating the same promotion leaves the file unchanged.

The converter requires a completed stable reduction, a failing replay with the same named assertion and production hashes, and a passing control with different production code. Both replays must reference that failure and use the exact reduced actions. Only bounded adapter actions, the scenario, the failure signature, the two revisions and the assertion fixture digest travel with a case. A changed Java fixture blocks the run until its assertions are reviewed and the case revalidated.

Ordinary `explore brush`, `hammer`, `frenchies` and `florafauna` runs, including regression watch, execute their own cases before generating seeds. Each runs in a new JVM and must return PASS. A failure stops the run. Case receipts use `sequence-case` and stderr. Seed receipts retain `exploration` and stdout. Historical runs and explicit replays bypass the saved cases so a known failure can still be investigated.

## Brush example

Run `python -B tools/workbench.py explore brush --steps 1`. Expect `brush-blocked-reselection-cec458f0bde6` to pass before the single seed. Its final Use must issue a new request while the prior Escape acknowledgement is queued. The historical implementation returned `FAIL:blocked-reselection`. Moving ACK before Use masks this defect. The separate Block & Brush BrushSequenceTest extends the sequence with ACK and ACCEPT to check that the new request survives. These Java checks cover request state only. Client controls, packets and world behavior require separate gameplay checks.

# Workbench integration checks

Run [affected integration checks](../workbench.md#change-driven-integration-checks) when a standalone feature is submitted for Full verification or reaches the workspace merge helper. Adopted dependency changes enter through the same path. Keep nightly review read-only. Before fast-forwarding, recheck the selected suites, official pins, clean participant revisions and evidence hashes. A stale pass cannot authorize a merge.

The [ecosystem registry](../../ecosystem.json) selects owners. The [runner](../../tools/workbench_integrations.py) expands all supported Minecraft lines across both loaders. Each repository owns provider coordinates, applicable combinations and gameplay assertions. Use only distributions published by the official project. A community port cannot fill an unsupported slot. Compile-only API fallbacks are excluded.

A feature preflight follows the shared paths and scenario list in the registry. A wheel-only change exercises just the two input owners on a representative target. The four-mod reload and explicit full matrix keep separate verification requirements. For each independent combined job, pin detached worktrees to the selected revisions, archive evidence before cleanup and keep input validation on the original checkouts. This lets independent clients overlap without sharing generated files, mutable worlds or the desktop.

Direct [mod set checks](../compatibility.md) also stage clean companion revisions in detached worktrees because Gradle composite builds write into each included build. Retain locks on all actual writable paths. The two-mod wheel check accepts an immutable Block & Brush package, so use a matching successful clean parity artifact after verifying its private copy against the recorded SHA-512. Otherwise assemble and hash a private copy under the Block & Brush lock, release that lock and run the scripted client under the Hammer lock. Continue checking the actual loaded providers.

A clean check identifies the runtime, completes its assertions and supplies fresh evidence. Workbench retains failed attempts. Passes are reusable only for identical inputs and a matching report. When a companion changes, rerun the combined check.

Git checkouts may use LF or CRLF for the same Python runner. Normalize CRLF only when hashing the runner source for the plan key. Hash receipts and logs byte for byte. Before a combined pass is recorded, copy the preparation and phase logs into its Workbench run directory and bind their hashes to an archived receipt. The original runner report stays available for diagnosis. Retirement can then move the checkout without losing the evidence. Missing or modified archived files invalidate reuse.

Every standalone mod remains installable on every supported target. Hide integration-only commands, controls, recipes, creative entries and equipment slots when the provider is absent. If an official compatible provider is added later, the next launch enables its features without replacing the standalone mod or changing its settings. Preserve recovery of existing player items even when an integration is unavailable.

The registry separates official projects from compatible game and loader pairs. A missing pin for a supported pair blocks verification. An unavailable pair skips the integration and keeps the standalone build. These rules apply to Workbench plans, runtime pins, Field Day, managed pack exports, local profile updates and release checks.

Server checks start without optional providers, then restart with the selected official releases. Both runs must use identical compiled classes and resources. Clients use the hidden input guard. The companion scenario checks Hammer diagnostics and reopens the save to check named tools and Frenchie ownership. The wheel scenario holds the binding through the tool swap. The native Frenchie mining light runs with no lighting provider, using both the default renderer and official Sodium builds.

See [running the matrix](../workbench.md#integration-checks).

Evaluate proposed script dependencies alongside the live selection. Keep the existing integration outcomes authoritative, record missed failures for comparison and require independent coverage of the affected launcher before reducing any suite.

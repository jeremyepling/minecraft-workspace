# Workbench integration checks

Run [affected integration checks](../workbench.md#change-driven-integration-checks) when a standalone feature is submitted for Full verification or reaches the workspace merge helper. Adopted dependency changes enter through the same path. Keep nightly review read-only. Before fast-forwarding, recheck the selected suites, official pins, clean participant revisions and evidence hashes. A stale pass cannot authorize a merge.

The [ecosystem registry](../../ecosystem.json) selects owners. The [runner](../../tools/workbench_integrations.py) expands all supported Minecraft lines across both loaders. Each repository owns provider coordinates, applicable combinations and gameplay assertions. Use only distributions published by the official project. A community port cannot fill an unsupported slot. Compile-only API fallbacks are excluded.

A clean check identifies the runtime, completes its assertions and supplies fresh evidence. Workbench retains failed attempts. Passes are reusable only for identical inputs and a matching report. When a companion changes, rerun the combined check.

Every standalone mod remains installable on every supported target. Hide integration-only commands, controls, recipes, creative entries and equipment slots when the provider is absent. If an official compatible provider is added later, the next launch enables its features without replacing the standalone mod or changing its settings. Preserve recovery of existing player items even when an integration is unavailable.

The registry separates official projects from compatible game and loader pairs. A missing pin for a supported pair blocks verification. An unavailable pair skips the integration and keeps the standalone build. These rules apply to Workbench plans, runtime pins, Field Day, managed pack exports, local profile updates and release checks.

Server checks start without optional providers, then restart with the selected official releases. Both runs must use identical compiled classes and resources. Clients use the hidden input guard. The companion scenario checks Hammer diagnostics and reopens the save to check named tools and Frenchie ownership. The wheel scenario holds the binding through the tool swap. The native Frenchie mining light runs with no lighting provider, using both the default renderer and official Sodium builds.

See [running the matrix](../workbench.md#integration-checks).

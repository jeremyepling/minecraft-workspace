# Workbench integration checks

The [ecosystem registry](../../ecosystem.json) selects owners. The [runner](../../tools/workbench_integrations.py) expands all supported Minecraft lines across both loaders. Each repository owns provider coordinates, applicable combinations and gameplay assertions. Use only distributions published by the official project. A community port cannot fill an unsupported slot. Compile-only API fallbacks are excluded.

A clean check identifies the runtime, completes its assertions and supplies fresh evidence. Workbench retains failed attempts. Passes are reusable only for identical inputs and a matching report. When a companion changes, rerun the combined check.

Server provider checks run with the selected mods and again without them. Clients use the hidden input guard. The companion scenario checks Hammer diagnostics and reopens the save to check named tools and Frenchie ownership. The wheel scenario holds the binding through the tool swap. The native Frenchie mining light runs with no lighting provider, using both the default renderer and official Sodium builds.

See [running the matrix](../workbench.md#integration-checks).

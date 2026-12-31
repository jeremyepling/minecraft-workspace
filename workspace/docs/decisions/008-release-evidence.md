# 008. Keep standalone release evidence separate from publishing

Frenchies owns its packaged-server runner and loader pins. The registry opts it into restart evidence with `packagedServer`. Workbench accepts the runner's JSON against the pinned release artifacts and keeps the observations in local history. It never starts an installer during a dashboard refresh. Fresh-server checks answer whether one released file can load and persist its entity. Pack author tests, modded multiplayer, resource measurements and hosted CI failures remain independent evidence.

The four standalone mods have different provider combinations and different gameplay probes. A successful compile cannot establish player behavior or support an unobserved marketing claim.

The [dependency watch](../dependency-watch.md) refreshes local candidates on explicit request. [Regression watch](../regression-watch.md) compares committed main changes with the last completed attempt and dispatches only its own jobs through the [existing scheduler](007-workbench-scheduler.md). It records the source revision, planned checks, gaps and receipt IDs. Matching completed runs are reused. A documentation-only change may inherit a previous watch result, while release checks require the candidate's own evidence.

[Release readiness](../release-readiness.md) joins the current revision, immutable jars, observations, registered standalone contracts and committed [marketing inputs](../release-marketing.md). Workbench records decisions separately from raw findings. A mismatched revision, changed candidate set or different watch attempt invalidates the respective decision. The owner remains responsible for the real release and any external communication.

The dashboard and MCP are read-only. The local CLI and scheduled controller own execution. New dependencies, media publication and upstream forks remain outside the patch-retirement authorization.

The CLI records [observed runtime versions](../dependency-watch.md#recording-a-runtime) separately from upstream metadata. A successful check belongs to one mod, commit, target and combination of loaded versions. A change to a support floor or development pin belongs in the mod checkout. Runtime history can inform that decision without changing the candidate review or extending a result to another revision.

The [automatic watch](../regression-watch.md#reusing-checks) may reuse equivalent local build inputs for scheduling. Feature submissions require exact parity. All comparisons preserve original IDs. [Permanent cases](../regression-cases.md) pin the assertion fixture and run independently of random seeds. [Efficiency measurements](../workbench.md#factory-efficiency) are diagnostic and cannot approve a build or release.

Only an explicit [scene recording](../release-marketing.md#replay-and-cut-a-scene) attaches the recorder to a protected scripted client. The workspace owns the local recording and cut receipts. Each mod owns the script that stages its world and action. The dashboard and release packet compare those receipts and published asset history with the candidate. A changed runtime path calls for visual review. An archived sequence without a known commit stays historical.

The release report, maintenance and merge gate resolve the same latest clean Full archive across direct and queued builds. Direct artifacts belong to the parity receipt ID. A failed or unfinished newer check, changed inputs or an invalid archive prevents fallback to older jars. Only the queue can dispatch work. A direct ID is usable for maintenance on the exact clean primary revision.

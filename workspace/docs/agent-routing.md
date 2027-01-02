# Minecraft agent routing

Use this guide for already authorized Minecraft work. Keep the coordinator's model, permissions and publishing owner unchanged. Jeremy's explicit instructions and applicable specialist rules take precedence, including the [reconstruction benchmark](../skills/minecraft-algorithm-benchmark/SKILL.md). Follow the owning checkout's guides and the required [handoffs](workbench.md#feature-handoffs). A tier never changes scope, grants access or waives a check.

## Named specialists

Choose the required specialist first. The files in [agents](../agents/) pin both fields. Launch by role with a focused brief and fresh context. Do not pass a conflicting override. For example, give a known GameTest to the playtester, a missing assertion to the scenario author and a failure with competing explanations to triage.

| Role | Model | Effort | Responsibility |
| --- | --- | --- | --- |
| minecraft_playtester | gpt-6.2-sol | medium | Run the assigned protected checks and verify target, fixture, result and gaps. |
| minecraft_release_editor | gpt-6.2-sol | medium | Draft player-facing material from the approved scope and evidence. |
| minecraft_scenario_author | gpt-6.2-sol | high | Design a reproducible fixture and an assertion that detects the failure. |
| minecraft_version_porter | gpt-6.2-sol | high | Compare or implement behavior and coverage across targets and loaders. |
| minecraft_regression_planner | gpt-6.2-sol | high | Select affected targets, controls and missing coverage. Read only. |
| minecraft_release_reviewer | gpt-6.2-sol | high | Independently check the exact candidate, evidence and claims. Read only. |
| minecraft_mod_reviewer | gpt-6.3-astra | medium | Independently evaluate gameplay, state and false passes. Read only. |
| minecraft_ecosystem_reviewer | gpt-6.3-astra | medium | Evaluate contracts, shared ownership and consumer impact. Read only. |
| minecraft_failure_triage | gpt-6.3-astra | medium | Separate competing causes and identify the smallest discriminating check. Read only. |

## Generic delegates

Handle short lookups and deterministic commands directly. Use scripts for inventory and monitoring when possible. For a separable assignment without a required role, check the available model list, use `fork_turns="none"` and explicitly set `model` and `reasoning_effort`. This applies to generic workers, explorers and default agents. A full-history fork inherits the parent settings. Do not use an unconfigured fork to select a tier.

| Task | Model | Effort |
| --- | --- | --- |
| Extract known fields from receipts, count log events or compare a bounded inventory | gpt-6-luna | high |
| Inspect supplied screenshots, layouts or capture sequences | gpt-6.1-terra | medium |
| Routine code, documentation, metadata or straightforward compatibility edits | gpt-6.2-sol | medium |
| Substantial implementation, test engineering or debugging with a clear design | gpt-6.2-sol | high |
| Analyze cross-system behavior or design a major API migration | gpt-6.3-astra | medium |
| Solve a difficult regression, coupled design problem or unresolved loader conflict | gpt-6.3-astra | high |

A visual comparison does not replace gameplay evidence or authorize a visible client. Leave launch and verification with the assigned owner. Preserve the reviewer and scenario author exchange for applicable regressions. Keep third-party packs off unless Jeremy explicitly requests one.

## Handoff and escalation

Give each worker one outcome, checkout and revision, scope, relevant guides and evidence, allowed writes, checks and return format. Keep edits disjoint. Include the authentication rules for any access work. Prefer an authenticated connector, service API or official CLI. Keep credentials out of logs. Keep one owner per check and one publishing owner per branch.

Escalate only the unresolved part when a discriminating check fails, evidence conflicts or design spans multiple systems. Give a fresh worker the failing case and the decision it must resolve. A fixed role keeps its tier. For a harder subproblem, give a fresh generic worker the relevant role brief and enforce the same access limits. Keep independent sign-off with the assigned reviewer. If Astra High still leaves a specific complex question, consider Astra xhigh for that question alone. Avoid Max and Ultra by default. Report the actual assignment, model, effort and reason for escalation briefly. Identify unknown settings as unverified.

For stale discovery, read the installed role file and skill. If the role appears without its pins, explicitly supply the same supported model and effort with fresh context when possible. If unavailable, use a fresh equivalent delegate only when it can honor the same instructions, access limits and independence. Otherwise handle permitted work directly with the matching skill and disclose the fallback. Leave required independent review outstanding until an independent reviewer completes it.

## Verify a refresh

Edit the tracked role files and this table together. From the source workspace run `python -B -m unittest discover -s tests -p test_agent_routing.py`. Install and check the copies using the [workspace installer](C:/code/minecraft/workspace-config/README.md#what-the-installer-copies). From the Minecraft root inspect the Minecraft role entries in `codex debug prompt-input` locally. Check each role's description, model and effort. Keep raw prompt contents private. Verify the recorded model and effort of future assignments separately. Existing conversations may retain an older tool list.

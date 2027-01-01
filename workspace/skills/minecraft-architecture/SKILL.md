---
name: minecraft-architecture
description: Document Minecraft ownership, integration contracts and architecture decisions when changing a boundary.
---

Read workspace/ARCHITECTURE.md, the project map, both sides of the contract and existing decisions. Identify the owner, consumer, payload, behavior without a provider and compatibility across versions. Keep gameplay and state in the owner and share only pure Java through the toolkit. Update registry, affected guides, a regression and the decision record together. Keep historical rationale in decisions and current policy in the registry. Verify reciprocal links, install the tracked workspace configuration and run its check.

For retained actions, use [minecraft-state-lifecycle](../minecraft-state-lifecycle/SKILL.md). Describe what expires, travels with its owner and stays in the save. Identify which server operation revalidates a delayed request and which test exercises that boundary.

Keep the target matrix and owning station adapters aligned when a provider boundary changes. Follow the [Field Day workflow](C:/code/minecraft/workspace/docs/test-worlds.md).

Follow the [version parity scope](../minecraft-version-parity/SKILL.md) for standalone mods. Keep experiments on 1.21.1 NeoForge. Send scope questions to the coordinator. For a full pass, trace the shared implementation and regression case across every declared target. Check loader registration, target overlays and generated resources for omissions.

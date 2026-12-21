# Compatibility

Read target directories and loader metadata in each checkout. Test matching game and loader pairs. Each standalone mod must load on its own with its declared platform dependencies. A combined launch must prove the loaded IDs before exercising a relationship. Keep a provider’s exact version and target with the evidence. A successful compile cannot establish runtime compatibility.

FloraFauna’s `-PdevMods=all` and Invoke-ModSet include all four standalone mods. Use `-CoreDir`, `-WorkshopDir`, `-HammerDir` and `-FrenchiesDir` for worktrees. The full NeoForge profile suffix is `builders-workshop-frenchies-hammer`. Previous saves stay where they are. Pass a closed save to the disposable runner to test an upgrade. Do not modify the original. The five-mod control check adds Wands from its playtest branch. See [controls](decisions/003-shared-controls.md).

Use [the compatibility workflow](../skills/minecraft-mod-compatibility/SKILL.md) for specific providers. AE2, Refined Storage and Sophisticated Backpacks have distinct platform support in Wands. Block & Brush’s provider contract is a design for future adapters.

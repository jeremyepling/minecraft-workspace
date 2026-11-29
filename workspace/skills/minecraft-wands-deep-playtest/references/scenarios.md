# Building Wands scenarios

Use the selected revision's `WandProps.ACTION_MODES` to derive the valid pairs and exercise Copy separately. At upstream `2ea49b4` the inventory was 47 pairs plus Copy.

| Modes | Cases |
|---|---|
| Direction, Row/Column, Fill, Area, Grid, Line, Circle, Box, Sphere, Rock | Place, Destroy, Replace and Use. Exercise face and facing changes, one- and two-click commits, matching state, hollow and solid shapes, offsets, limits, and deterministic Rock seeds. For Grid include an asymmetric 4×2 layout with unequal gaps on floor, ceiling and wall. |
| Copy and Paste | Copy a sparse asymmetric build. Paste with Place, Destroy and Replace. Check rotation, mirror, gaps, blocked cells, multiple passes past the wand limit, and waterlogged cells. Save, rename, rejoin and reload. Include a blank selector destination, a blueprint inside a shulker, offsets around signed packing boundaries, and a saved blueprint from an earlier supported format. |
| Vein | Destroy, Replace and Use. Check a branching seam at, below and above the configured limit, diagonal adjacency, matching-state behavior and a different ore as an untouched control. |
| Blast | Destroy. In Survival check lack of TNT, radius-specific cost, offhand and stored supply priority, a protected target, and exact remaining TNT. Check Creative and disabled settings where applicable. |

Cross-cutting cases for each relevant action include Creative and Survival, offhand versus inventory, shulker and Magic Bag capacity, named components, wrong or nearly broken tools, partial XP and material success, per-tier settings, claim boundaries, waterlogged blocks and block entities. Exercise Use on representative tool actions and mud with one versus two water buckets. Undo and redo should check both halves of a multipart block, container contents, later player edits and dimension boundaries.

For client coverage, select each mode, cycle actions, pin, nudge, rotate, cancel a two-click selection, and commit against a known target. Check default and rebound controls, HUD and preview alignment, item and selector menus, server persistence, and one real dedicated-server connection. Use the same fixtures for shader and recipe-overlay checks with installed compatible builds where available.

For claim coverage, test a non-op owner inside, a guest outside and inside, and an edit spanning the boundary. Apply the same controls to applicable worlds for Place, Destroy, Replace, Use, Paste, Blast and Creative history. Verify loaded provider versions, permissions, feedback and resource deltas.

## Existing starting points

- Wands `tests/gametest` and `:1.21.1-fabric:runGameTest` for the repo's accounting and history regressions. `versions/1.21.1-fabric/build/gametest/results.xml` has case-level results. `BUILD.md` and `.github/scripts/targets.py` describe production artifact checks.
- `C:/code/minecraft/workspace/claim-gameplay/verification.html` for saved claim results and fixtures. Reuse real provider setups that match the selected target.
- `C:/code/minecraft/workspace/evidence/wands/full-compatibility/` and `C:/code/minecraft/workspace/evidence/wands-blueprint-regressions/runtime/` for historical blueprint assertions and runner adapters. Stage their inputs for the selected revision before using them.
- `C:/code/minecraft/workspace/evidence/wands-blueprints-45369b6/` for a prior preview client probe and Quilt server setup. Check dependency availability and versions for the revision under test.

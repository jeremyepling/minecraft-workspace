"""Console fixtures for two-phase 26.3 Fabric Field Day persistence checks."""

import json
import re
from uuid import UUID


def _component_stack(kit, stock_slot, stock_item, configured_item, components, title, marker):
    fixture_slot = "container.24"
    stock = f"items block {kit} container.{stock_slot}"
    sample = f"items block {kit} {fixture_slot}"
    # Keep the baseline item in its original slot and the configured item in a
    # previously empty slot, so the baseline alone cannot satisfy readback.
    return {
        "title": title,
        "pre": {
            "stock": f"if block {kit} minecraft:barrel if {stock} {stock_item}",
            "unseeded": f"unless {sample} *",
        },
        "setup": [f"item replace block {kit} {fixture_slot} with {configured_item}[{components}] 1"],
        "checks": {
            marker: f"if {sample} {configured_item}[{components},minecraft:count~1]",
            "stock": f"if {stock} {stock_item} unless {stock} {configured_item}[{components}]",
            "nearby-empty": f"unless items block {kit} container.25 * unless items block {kit} container.26 *",
        },
    }


def _hammer(name):
    # MiningModeData.CODEC fields for a valid Resonant 5x5 mode and favorite.
    mode = '{shape:"flat_5x5",radius:2,maxBlocksToBreak:25,ignoreToolRestrictions:0b,favorites:4}'
    return _component_stack(
        "-8 64 17", 0, "hammer:hammer", "hammer:resonant_hammer",
        f"minecraft:custom_name={name},hammer:multi_block_mining={mode},hammer:hammer_charge=17",
        "Hammer Resonant mining mode and charge", "mining-mode-and-charge",
    )


def _workshop(token, name):
    # BrushMemory stores a Gson BrushSettings record under the active wheel
    # mode's key. Include the non-default settings and a signed Java long seed.
    settings = {
        "mode": "paint", "pattern": "patches", "mix": ["minecraft:blue_wool"],
        "darker": False, "intensity": 65, "size": 5, "reach": 6,
        "seed": int.from_bytes(bytes.fromhex(token[:16]), "big", signed=True),
        "depth": 0, "mask": 7, "similar": False, "stairs": "", "walls": "", "slabs": "",
        "shape": "FULL", "tuning": {"weight": 70, "range": 1, "variation": 1, "reversed": False},
        "preserveShape": False,
    }
    preset = json.dumps(settings, separators=(",", ":"))
    memory = f"""{{"builders_workshop:brush":"paint","builders_workshop:brush_paint":'{preset}'}}"""
    return _component_stack(
        "0 64 17", 1, "builders_workshop:paintbrush", "builders_workshop:paintbrush",
        f"minecraft:custom_name={name},minecraft:custom_data={memory}",
        "Builder's Workshop Paintbrush paint preset", "paint-preset",
    )


def _flora_fauna(token):
    kit = "8 64 17"
    plot = "10 64 22"
    identity = UUID(hex=token).bytes
    ints = [str(int.from_bytes(identity[i:i + 4], "big", signed=True)) for i in range(0, 16, 4)]
    anchor_id = "anchor_id:[I;" + ",".join(ints) + "]"
    # StorageDestination.CODEC for the explicit link to the real station barrel.
    destination = "{pos:[I;8,64,17],priority:100,linked:1b}"
    stock = f"if block {kit} minecraft:barrel if items block {kit} container.0 florafauna:ferric_poppy"
    return {
        "title": "FloraFauna Storage Anchor identity and linked barrel",
        "pre": {
            "stock": stock,
            "unseeded": f"if block {plot} minecraft:air",
        },
        "setup": [
            f"setblock {plot} florafauna:storage_anchor",
            f"data merge block {plot} {{{anchor_id},LinkedContainers:[{destination}]}}",
        ],
        "checks": {
            "anchor-identity": f"if block {plot} florafauna:storage_anchor if data block {plot} {{{anchor_id}}}",
            "manual-link": f"if data block {plot} LinkedContainers[{destination}]",
            "single-link": f"unless data block {plot} LinkedContainers[1]",
            "stock": stock,
        },
    }


def case(mod, token):
    """Return phase-one setup and conditions to probe in both server phases."""
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        raise ValueError("Expected a lowercase UUID hex run token")
    name = f'{{text:"Field Day {token}"}}'
    if mod == "hammer":
        return _hammer(name)
    if mod == "builders-workshop":
        return _workshop(token, name)
    if mod == "florafauna":
        return _flora_fauna(token)
    raise ValueError(f"Unknown persistence case: {mod}")

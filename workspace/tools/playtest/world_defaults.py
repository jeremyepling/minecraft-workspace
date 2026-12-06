"""Build the optional Stable Test World datapack for a playtest profile."""

from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


DATA_PACK_FORMATS = {"1.21.11": [94, 1], "26.1.2": [101, 1], "26.3": [121, 0]}
NAMESPACE = "playtest_world_defaults"
MARKER = f"{NAMESPACE}:setup applied"


def world_defaults(minecraft: str) -> bytes:
    pack_format = DATA_PACK_FORMATS[minecraft]
    metadata = {
        "pack": {
            "description": "Stable Test World: clear weather, fixed noon, no fire spreading or mob griefing.",
            "min_format": pack_format,
            "max_format": pack_format,
        }
    }
    commands = (
        "execute in minecraft:overworld run weather clear",
        "execute in minecraft:overworld run time set 6000",
        "gamerule minecraft:advance_weather false",
        "gamerule minecraft:advance_time false",
        "gamerule minecraft:fire_spread_radius_around_player 0",
        "gamerule minecraft:mob_griefing false",
        f"data modify storage {MARKER} set value 1b",
    )
    data = BytesIO()
    with ZipFile(data, "w") as pack:
        entries = {
            "pack.mcmeta": json.dumps(metadata, indent=2) + "\n",
            "data/minecraft/tags/function/load.json": json.dumps({"values": [f"{NAMESPACE}:load"]}) + "\n",
            f"data/{NAMESPACE}/function/load.mcfunction": (
                f"execute unless data storage {MARKER} run function {NAMESPACE}:apply\n"
            ),
            f"data/{NAMESPACE}/function/apply.mcfunction": "\n".join(commands) + "\n",
        }
        for name, contents in entries.items():
            # Stable entry metadata lets an installed copy be compared byte for byte.
            pack.writestr(ZipInfo(name), contents, compress_type=ZIP_DEFLATED)
    return data.getvalue()

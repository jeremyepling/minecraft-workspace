"""Build Stable Test World as an optional datapack or an automatic profile mod."""

from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


DATA_PACK_FORMATS = {"1.21.11": [94, 1], "26.1.2": [101, 1], "26.3": [121, 0]}
NAMESPACE = "playtest_world_defaults"
MARKER = f"{NAMESPACE}:setup applied"
AUTOMATIC_JAR = "stable-test-world-26.1.2.jar"


def world_defaults(minecraft: str, loader: str | None = None) -> bytes:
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
    load = f"execute unless data storage {MARKER} run function {NAMESPACE}:apply\n"
    mod_metadata = {}
    if loader:
        if minecraft != "26.1.2":
            raise ValueError("Automatic playtest settings target Minecraft 26.1.2")
        # The load tag runs before the first world tick. Gate on age rather than clock time,
        # since players can reset the daylight clock independently of the world's age.
        load = (
            f"execute unless data storage {MARKER} run function {NAMESPACE}:check_new_world\n"
        )
        if loader == "fabric":
            mod_metadata["fabric.mod.json"] = json.dumps({
                "schemaVersion": 1, "id": NAMESPACE, "version": "1.0.0",
                "name": "Stable Test World", "depends": {"minecraft": "26.1.2"},
            })
        elif loader == "neoforge":
            mod_metadata["META-INF/neoforge.mods.toml"] = f'''modLoader = "lowcodefml"
loaderVersion = "[1,)"
license = "All Rights Reserved"
[[mods]]
modId = "{NAMESPACE}"
version = "1.0.0"
displayName = "Stable Test World"
[[dependencies.{NAMESPACE}]]
modId = "minecraft"
type = "required"
versionRange = "[26.1.2]"
ordering = "NONE"
side = "BOTH"
'''
        else:
            raise ValueError(f"Unsupported loader: {loader}")
        storage = f"{NAMESPACE}:setup"
        mod_metadata[f"data/{NAMESPACE}/function/check_new_world.mcfunction"] = "\n".join((
            f"execute in minecraft:overworld store result storage {storage} age int 1 run time query gametime",
            f"execute if data storage {storage} {{age:0}} run function {NAMESPACE}:apply",
            f"data remove storage {storage} age",
            "",
        ))

    data = BytesIO()
    with ZipFile(data, "w") as pack:
        entries = {
            "pack.mcmeta": json.dumps(metadata, indent=2) + "\n",
            "data/minecraft/tags/function/load.json": json.dumps({"values": [f"{NAMESPACE}:load"]}) + "\n",
            f"data/{NAMESPACE}/function/load.mcfunction": load,
            f"data/{NAMESPACE}/function/apply.mcfunction": "\n".join(commands) + "\n",
        }
        for name, contents in (entries | mod_metadata).items():
            # Stable entry metadata lets an installed copy be compared byte for byte.
            pack.writestr(ZipInfo(name), contents, compress_type=ZIP_DEFLATED)
    return data.getvalue()

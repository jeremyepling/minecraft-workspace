"""Audit saved catalog blocks, camera readbacks and vanilla capture conditions."""
import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from verify_world import read_nbt, region_reader


def audit(root):
    def read(path):
        return json.loads(path.read_text())

    def xyz(b):
        return tuple(b[k] for k in ("x", "y", "z"))

    views = read(root / "views.json")
    pages = defaultdict(dict)
    for block in read(root / "layout.json")["blocks"]:
        pages[block["page"]][xyz(block)] = block["block_id"].removeprefix("minecraft:")
    world = root / "client/saves/Palette Lab"
    stored = region_reader(world)
    counts, differing = {}, []
    registry = set(read(root / "runtime-block-registry.json"))
    intended = {"minecraft:" + name for layout in pages.values() for name in layout.values()}
    saved_ids = set()
    for layout in pages.values():
        for pos, name in layout.items():
            actual = stored(*pos)[0]
            if actual == name:
                saved_ids.add("minecraft:" + actual)
            else:
                differing.append(dict(pos=pos, intended=name, actual=actual))
    splits = defaultdict(set)
    preview = Image.new("RGB", (3 * 480, 327), "#17212a")
    first_splits = set()
    for v in views:
        prefix = root / "captures" / v["id"]
        pose = read(prefix.with_suffix(".json"))
        assert pose["clock_ticks"] % 24000 == 6000 and not pose["raining"] and not pose["thundering"]
        assert pose["hud_hidden"] and pose["minecraft_version"] == "26.3"
        actual = {xyz(b): b["block_id"] for b in read(prefix.with_name(prefix.name + "-blocks.json"))}
        expected = pages[v["page"]]
        assert actual.keys() == expected.keys()
        matches = [n for pos, n in expected.items() if actual[pos] == n]
        splits[v["split"]].update(matches)
        counts[v["id"]] = dict(page=v["page"], split=v["split"], checked=len(actual), correct=len(matches))
        with Image.open(prefix.with_suffix(".png")) as shot:
            assert shot.size == tuple(pose["image_size"])
            if v["split"] not in first_splits and len(first_splits) < 3:
                x = len(first_splits) * 480
                first_splits.add(v["split"])
                preview.paste(ImageOps.contain(shot, (480, 300)), (x, 0))
                ImageDraw.Draw(preview).text((x + 8, 308), v["id"] + " | " + v["split"], fill="white")
    preview.save(root / "capture-preview.png")
    result = dict(runtime_blocks=len(registry), requested_block_ids=len(intended), missing_from_layout=sorted(registry-intended),
                  saved_matching_ids=len(saved_ids), saved_without_matching_position=sorted(intended-saved_ids),
                  verified_ids_by_split={k: len(v) for k,v in splits.items()}, saved_mismatches=differing, views=counts)
    rules = read_nbt(gzip.decompress((world / "data/minecraft/game_rules.dat").read_bytes()))["data"]
    result["random_tick_speed"] = rules.get("minecraft:random_tick_speed", 3)
    (root / "capture-audit.json").write_text(json.dumps(result, indent=1))
    print({k:v for k,v in result.items() if isinstance(v,int)}, "views", len(counts), "saved mismatches",len(differing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    audit(parser.parse_args().root)

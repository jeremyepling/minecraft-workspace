"""Standalone Practice Worlds. The older shared mod-area and Frenchies tour contracts stay intact."""
import json
from pathlib import Path
import re
import textwrap

LAYOUT = Path(__file__).resolve().parents[2] / "worlds/practice.json"
RISKS = {"persistence", "interaction", "multiplayer", "irreversible"}
COLORS = ("cyan", "orange", "blue", "lime", "purple", "yellow")
FLOOR = (-5, 63, -11, 5, 70, -3)
BUTTON = "minecraft:stone_button[face=wall,facing=south]"
STOCK = "minecraft:barrel[facing=up]"


def _board(label, text):
    lines = [label, *textwrap.wrap(text, width=15, break_long_words=False, break_on_hyphens=False)]
    if len(lines) > 4 or any(len(line) > 15 for line in lines):
        raise ValueError(f"Too long for a sign: {text}")
    return lines + [""] * (4 - len(lines))


def signs(station):
    a, b = station["variants"]
    return {
        -4: [station["title"], "Supplies", "Open barrel", "Keep slots"],
        -2: _board("Try A", a["action"]),
        -1: _board("Look for", a["expect"]),
        1: _board("Try B", b["action"]),
        2: _board("Look for", b["expect"]),
        3: _board("Retry", station["retry"]),
        4: ["Reset Station", "Clear rim area", "Remove gear", "Press below"],
    }


def validate(mod_id, spec):
    """Restrict the data-only recipe to this mod and a single marked working area per station."""
    def check(ok, problem):
        if not ok:
            raise ValueError(f"Invalid {mod_id} practice station: {problem}")

    def printable(value):
        return isinstance(value, str) and value.isascii() and value.isprintable() and value.strip()

    def block_id(value):
        return isinstance(value, str) and re.fullmatch(r"(minecraft|" + re.escape(mod_id) + r"):[a-z0-9_]+", value)

    check(printable(spec["name"]) and re.fullmatch(r"[A-Za-z &]+", spec["name"]), "name")
    stations = spec["stations"]
    check(isinstance(stations, list) and 2 <= len(stations) <= 12, "station count")
    seen = set()
    for index, station in enumerate(stations):
        key = station["id"]
        check(re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", key) and key not in seen, "exercise ID")
        seen.add(key)
        check(station["origin"] == [20 * index, 64, -80 if mod_id == "frenchies" else -8]
              and all(type(v) is int for v in station["origin"]), "fixed lane spacing")
        check(printable(station["title"]) and len(station["title"]) <= 15, "title")
        for field in ("keywords", "risks", "kit", "supplies"):
            seq = station[field]
            check(isinstance(seq, list) and seq and all(map(printable, seq)), field)
        check(set(station["risks"]) <= RISKS, "risks")
        check(1 <= len(station["kit"]) <= 9 and len(stock(station)) <= 26, "kit or barrel capacity")
        for item in stock(station):
            name, _, count = item.partition(" ")
            check(block_id(name) and (item == name or
                  re.fullmatch(r"[1-9][0-9]?", count) and int(count) <= 64), "item " + item)
        check(isinstance(station["plots"], list) and station["plots"], "empty plot")
        for plot in station["plots"]:
            p = plot["bounds"]
            check(block_id(plot["block"]) and len(p) == 6 and all(type(v) is int for v in p)
                  and all(FLOOR[i] <= p[i] <= p[i+3] <= FLOOR[i+3] for i in range(3)), "plot bounds")
        check(len(station["variants"]) == 2 and printable(station["retry"])
              and all(printable(v[k]) for v in station["variants"] for k in ("action", "expect")), "instructions")
        signs(station)
    return spec


def world(mod_id):
    data = json.loads(LAYOUT.read_text(encoding="utf8"))
    if data.get("schema") != 1 or mod_id not in data["worlds"]:
        raise ValueError(f"Missing practice stations for {mod_id}")
    return validate(mod_id, data["worlds"][mod_id])


def stock(station):
    return station["kit"] + station["supplies"]


def select(recipe, mod_id, exercise):
    spec = world(mod_id)
    stations = spec["stations"]
    key = stations[0]["id"] if exercise is None else exercise
    selected = next((station for station in stations if station["id"] == key), None)
    if selected is None:
        raise ValueError(f"Unknown {mod_id} exercise: {key}")
    x, y, z = selected["origin"]
    recipe.update(practice=dict(spec, exercise=key), name=spec["name"], spawn=[x, y, z + 4])


def coords(station, *bounds):
    x, _, z = station["origin"]
    return " ".join(str(n + (x, 0, z)[i % 3]) for i, n in enumerate(bounds))


def component(recipe, text):
    return json.dumps(json.dumps(text) if recipe["minecraft"] == "1.21.1" else text)


def restore(station):
    # Clear top down so supports never turn the original flowers or fixtures into extra drops.
    for height in range(FLOOR[4], 63, -1):
        yield f"fill {coords(station, -5, height, -11, 5, height, -3)} minecraft:air"
    yield f"fill {coords(station, -5, 63, -11, 5, 63, -3)} minecraft:grass_block"
    for plot in station["plots"]:
        yield f"fill {coords(station, *plot['bounds'])} {plot['block']}"
    for slot, item in enumerate(stock(station)):
        yield f"item replace block {coords(station, -4, 64, 0)} container.{slot} with {item}"


def rim_color(station):
    index = station["origin"][0] // 20
    return "minecraft:" + COLORS[index % len(COLORS)] + "_concrete"


def reset(station):
    """All checks precede writes to the world. Never touch a player, entity or neighboring plot."""
    def refuse(condition, reason):
        return f"execute {condition} run return run function practice:blocked/{reason}"

    x, _, z = station["origin"]
    key = station["id"]
    barrel = coords(station, -4, 64, 0)
    for dx in (-6, 6):
        for dz in (-12, 1):
            yield refuse(f"unless loaded {coords(station, dx, 64, dz)}", "occupied")
    yield refuse(f"if entity @e[x={x-6},y=62,z={z-12},dx=12,dy=9,dz=10]", "occupied")
    yield refuse(f"if entity @e[type=minecraft:hopper_minecart,x={x-5},y=62,z={z-1},dx=2,dy=2,dz=2]", "stock")
    yield refuse(f"unless block {barrel} {STOCK}", "stock")
    yield refuse(f"if block {coords(station, -4, 63, 0)} minecraft:hopper", "stock")
    yield refuse(f"if data block {barrel} LootTable", "stock")
    # Normalize only legitimate depletion. A complete serialized comparison detects renamed,
    # filled, oversized or foreign stock, and also protects any extra slots and barrel metadata.
    scratch = "storage practice:reset"
    yield refuse(f"unless data storage practice:stock {key}.Items[0]", "stock")
    yield f"data modify {scratch} expected set from storage practice:stock {key}"
    yield f"data modify {scratch} seen set from block {barrel}"
    for slot, item in enumerate(stock(station)):
        entry = f"Items[{{Slot:{slot}b}}]"
        count = int(item.partition(" ")[2] or "1")
        yield refuse(f"if data {scratch} seen.{entry} unless items block {barrel} container.{slot} "
                     f"*[count~{{min:1,max:{count}}}]", "stock")
        yield f"execute unless data {scratch} seen.{entry} run data remove {scratch} expected.{entry}"
        for path in ("expected", "seen"):
            yield f"data remove {scratch} {path}.{entry}.count"
    yield f"execute store success {scratch} changed byte 1 run data modify {scratch} expected set from {scratch} seen"
    yield refuse(f"unless data {scratch} {{changed:0b}}", "stock")
    # Removing a support can break a torch outside the plot or release water through a hole.
    # Require the original solid rim, undisturbed subsoil and air clearance before any fill.
    for dx in range(-6, 7):
        for dz in range(-12, -1):
            yield refuse(f"unless block {coords(station, dx, 71, dz)} minecraft:air", "boundary")
            if dx in (-6, 6) or dz in (-12, -2):
                yield refuse(f"unless block {coords(station, dx, 63, dz)} {rim_color(station)}", "boundary")
                for y in range(64, 71):
                    yield refuse(f"unless block {coords(station, dx, y, dz)} minecraft:air", "boundary")
                continue
            below = coords(station, dx, 62, dz)
            yield refuse(f"unless block {below} minecraft:dirt unless block {below} minecraft:grass_block", "boundary")
            # Even an empty container can be owned, linked or hold a pending passenger.
            for y in range(63, 71):
                yield refuse(f"if data block {coords(station, dx, y, dz)} id", "container")
    yield from restore(station)
    yield 'data modify storage practice:reset result set value "ready"'
    yield 'tellraw @a[distance=..12] {"text":"' + station["title"] + ' reset. Supplies restored.","color":"green"}'

def build_stations(recipe):
    stations = recipe["practice"]["stations"]
    _, _, z = stations[0]["origin"]
    end = stations[-1]["origin"][0] + 6
    for modern, legacy in (("spawn_mobs", "doMobSpawning"), ("advance_weather", "doWeatherCycle"),
                           ("advance_time", "doDaylightCycle"), ("command_block_output", "commandBlockOutput")):
        rule = legacy if recipe["minecraft"] == "1.21.1" else "minecraft:" + modern
        yield f"gamerule {rule} false"
    yield "time set day"
    yield "weather clear"
    yield f"fill -6 63 {z+3} {end} 63 {z+5} minecraft:smooth_stone"
    if "frenchies" in recipe["stations"]:
        # Join the existing agility approach without rebuilding any part of the tour.
        yield "fill -1 63 -74 0 63 -51 minecraft:dirt_path"
        label = component(recipe, "Frenchies Training Grounds")
        yield ("data modify entity @e[type=minecraft:text_display,tag=fieldday_label,"
               f"x=1,y=67,z=3,distance=..1,limit=1] text set value {label}")
    for index, station in enumerate(stations):
        key, title = station["id"], station["title"]
        x, _, _ = station["origin"]
        color = rim_color(station)
        barrel = coords(station, -4, 64, 0)
        yield f"fill {coords(station, -6, 63, -12, 6, 63, -2)} {color}"
        yield f"fill {coords(station, -5, 63, -1, 5, 63, 2)} minecraft:stone_bricks"
        yield f"fill {coords(station, 0, 63, -1, 0, 63, 4)} {color}"
        for dx in (-5, 5):
            yield f"fill {x+dx} 64 {z} {x+dx} 66 {z} {color}"
            yield f"setblock {x+dx} 67 {z} minecraft:sea_lantern"
        yield f"fill {x-5} 67 {z} {x+5} 67 {z} minecraft:sea_lantern"
        yield f"setblock {barrel} {STOCK}{{CustomName:{component(recipe, title + ' supplies')}}}"
        yield (f"setblock {x+4} 64 {z} minecraft:command_block"
               f'{{Command:"function practice:reset/{key}",TrackOutput:0b}}')
        yield f"setblock {x+4} 64 {z+1} {BUTTON}"
        directions = [f"Station {index+1}/{len(stations)}", "Stone path",
                      "< " + stations[index-1]["title"] if index else "Start here",
                      stations[index+1]["title"] + " >" if index+1 < len(stations) else "End of path"]
        for dx, text in (signs(station) | {-3: directions}).items():
            if dx not in (-4, 4):
                yield f"setblock {x+dx} 64 {z} minecraft:stone_bricks"
            lines = ",".join(component(recipe, line) for line in text)
            yield (f"setblock {x+dx} 65 {z} minecraft:spruce_sign[rotation=0]"
                   f'{{is_waxed:1b,front_text:{{messages:[{lines}],color:"white",has_glowing_text:1b}}}}')
        label = component(recipe, f"{index+1:02d}  {title}")
        yield (f"summon minecraft:text_display {x+0.5} 67.35 {z+1.1} "
               f'{{billboard:"center",alignment:"center",text:{label},shadow:1b,background:0,brightness:{{sky:15,block:15}}}}')
        yield from restore(station)
        yield f"data modify storage practice:stock {key} set from block {barrel}"
    spawn = " ".join(map(str, recipe["spawn"]))
    yield f"setworldspawn {spawn} 180" + ("" if recipe["minecraft"] == "1.21.1" else " 0")


def prepare(pack, recipe):
    base = pack / "data/practice"
    def function(name, lines):
        path = base / f"function/{name}.mcfunction"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf8")

    spec = recipe["practice"]
    recipe["buildOnly"].append("assemble_practice.mcfunction")
    function("assemble_practice", build_stations(recipe))
    for station in spec["stations"]:
        function("reset/" + station["id"], reset(station))
    for reason, remedy in {
        "occupied": "Clear the colored plot of people, animals, vehicles and drops. Stay nearby and retry.",
        "container": "Remove containers and machines from the colored plot. Then retry.",
        "boundary": "Clear attachments and builds above the rim. Restore the colored border and dirt below the floor.",
        "stock": "Remove personal items and hoppers. Leave only original stock in its own slots, then retry.",
    }.items():
        function("blocked/" + reason, [
            f'data modify storage practice:reset result set value "{reason}"',
            'tellraw @a[distance=..12] {"text":"Reset paused. ' + remedy + '","color":"yellow"}',
        ])
    selected = next(s for s in spec["stations"] if s["id"] == spec["exercise"])
    x, y, z = recipe["spawn"]
    function("starter", [
        "execute if data storage practice:arrival initialized run return fail",
        "execute if data entity @s Inventory[0] run return fail",
        f"tp @s {x+0.5} {y} {z+0.5} 180 0",
        *(f"item replace entity @s hotbar.{i} with {item}" for i, item in enumerate(selected["kit"])),
        'tellraw @s {"text":"Walk along the stone path to find other stations. Only the colored plot and supplies reset."}',
    ])
    # A hidden advancement fires once. The world-level latch also survives a new UUID,
    # an advancement reset and a completely emptied inventory. No persistent tick loop.
    function("welcome", [
        "execute unless data storage practice:arrival initialized unless data entity @s Inventory[0] run function practice:starter",
        "data modify storage practice:arrival initialized set value 1b",
    ])
    path = base / "advancement/welcome.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"criteria": {"join": {"trigger": "minecraft:tick"}},
                                "rewards": {"function": "practice:welcome"}}), encoding="utf8")


def load(send, probe, recipe):
    stations = recipe["practice"]["stations"]
    z = stations[0]["origin"][2]
    end = stations[-1]["origin"][0] + 6
    send(f"forceload add -6 {z-12} {end} {z+6}")
    probe("execute " + " ".join(f"if loaded {x} 64 {depth}" for x in range(-6, end + 16, 16)
                                for depth in (z-12, z, z+6) if x // 16 <= end // 16), "practice-loaded")


def verify(send, probe, recipe):
    send("function practice:assemble_practice")
    for station in recipe["practice"]["stations"]:
        key = station["id"]
        barrel = coords(station, -4, 64, 0)
        button = coords(station, 4, 64, 1)
        control = coords(station, 4, 64, 0)
        floor = coords(station, 0, 63, -3)
        probe(f'execute if block {button} {BUTTON} if data block {control} {{Command:"function practice:reset/{key}"}}'
              f" if block {barrel} {STOCK} if data block {barrel} CustomName "
              + " ".join(f"if data block {coords(station, dx, 65, 0)} front_text.messages[3]"
                         for dx in signs(station)), key + "-board")
        # Exercise the installed command block after depleting a slot and marking the floor.
        # Never publish an archive with a broken control or a stale success flag.
        send(f"setblock {floor} minecraft:diamond_block")
        send(f"item replace block {barrel} container.0 with minecraft:air")
        send("data remove storage practice:reset result")
        send(f"setblock {button} {BUTTON[:-1]},powered=true]")
        probe(f'execute if data block {control} LastExecution if data storage practice:reset {{result:"ready"}}'
              f" if block {floor} minecraft:grass_block", key + "-reset")
        send(f"setblock {button} {BUTTON}")
        checks = []
        for slot, item in enumerate(stock(station)):
            name, _, count = item.partition(" ")
            checks.append(f"if items block {barrel} container.{slot} {name}[count={count or 1}]")
        probe("execute " + " ".join(checks), key + "-stock")
        # Use a surviving cell per material where later fills overlap earlier ones.
        cells = {}
        for plot in station["plots"]:
            a, b, c, d, e, f = plot["bounds"]
            for x in range(a, d+1):
                for y in range(b, e+1):
                    for z in range(c, f+1):
                        cells[x, y, z] = plot["block"]
        samples = {block: point for point, block in cells.items()}
        probe("execute " + " ".join(f"if block {coords(station, *point)} {block}"
                                    for block, point in samples.items()), key + "-plot")
    probe("execute unless data storage practice:arrival initialized", "practice-unclaimed")

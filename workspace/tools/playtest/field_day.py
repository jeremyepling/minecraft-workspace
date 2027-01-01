"""Build Practice Worlds for the jars in a dedicated runtime. No save upgrades."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tomllib
import zipfile

if __package__:
    from . import practice, world_recipe
else:
    import practice
    import world_recipe

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE / "tools"))
from ecosystem import integration_policy, supported_providers
LAYOUT = WORKSPACE / "worlds/field-day.json"
OWNED = world_recipe.OWNED


def select_mods(mods, selected):
    wanted = set(selected)
    if not wanted or not wanted <= OWNED or not wanted <= mods.keys():
        raise ValueError(f"Expected installed first-party mods, got {sorted(wanted)}")
    exclude = {mods[key] for key in (mods.keys() & OWNED) - wanted}
    if exclude.intersection(mods[key] for key in wanted):
        raise ValueError("Cannot split mods packaged in one jar")
    return {k: v for k, v in mods.items() if v not in exclude}, exclude


def inventory(runtime, loader):
    found = {}
    for jar in sorted((runtime / "mods").glob("*.jar")):
        with zipfile.ZipFile(jar) as z:
            if loader == "fabric" and "fabric.mod.json" in z.namelist():
                ids = [json.loads(z.read("fabric.mod.json"))["id"]]
            elif loader == "neoforge" and "META-INF/neoforge.mods.toml" in z.namelist():
                metadata = tomllib.loads(z.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
                ids = [m["modId"] for m in metadata["mods"]]
            elif {"META-INF/neoforge.mods.toml", "fabric.mod.json"}.intersection(z.namelist()):
                raise ValueError(f"Wrong loader for {jar.name}, expected {loader}")
            else:
                continue
            for key in ids:
                if key in found:
                    raise ValueError(f"Duplicate mod {key}: {found[key]} and {jar.name}")
                found[key] = jar.name
    return found


def resolve(version, loader, mods, stations=None, exercise=None):
    layout = json.loads(LAYOUT.read_text(encoding="utf8"))
    target = layout.pop("targets").get(version)
    if not target or loader not in ("fabric", "neoforge"):
        raise ValueError(f"Unsupported Field Day target {version} {loader}")
    policy = integration_policy()
    supported = supported_providers(policy, f"{version}-{loader}")
    mods = set(mods) - (set(policy["providerTargets"]) - supported)
    create = target["create"] if "create" in mods else "none"
    if create == "native":
        layout["createSha512"] = target["createSha512"]
    providers = []
    for mod, dependencies in layout.pop("providers").items():
        if mod in mods:
            if not set(dependencies).issubset(mods):
                raise ValueError(f"{mod} requires {dependencies}")
            providers.append(mod)
    available = OWNED.intersection(mods)
    if stations is None and len(available) > 1:
        raise ValueError("Select one mod with --mods or specify the required --stations for an integration")
    stations = available if stations is None else set(stations)
    if not stations or not stations <= available:
        raise ValueError("Select stations belonging to installed first-party mods")
    kits = {key: kit for key, kit in layout.pop("kits").items() if key in stations}
    layout.update(minecraft=version, loader=loader, loaderVersion=target[loader],
                  java=target["java"], format=target["format"], create=create, providers=providers,
                  kits=kits, mods=sorted(mods), stations=sorted(stations), functions=[], checks={}, jars=[], buildOnly=[])
    if len(available) == 1:
        practice.select(layout, next(iter(stations)), exercise)
    elif exercise is not None:
        raise ValueError("An exercise needs a standalone world")
    return layout


def kit_commands(recipe):
    # The south apron is outside the dog's main approach and the post office.
    for mod, kit in recipe["kits"].items():
        x = kit["x"]
        yield f"fill {x-2} 63 15 {x+2} 63 19 minecraft:smooth_stone"
        yield f"setblock {x} 64 17 minecraft:barrel[facing=up]"
        for plot in kit["plots"]:
            yield f"fill {plot['bounds']} {plot['block']}"
        lines = [kit["title"], "Open barrel", *kit["instructions"]]
        if recipe["minecraft"] == "1.21.1":
            lines = [json.dumps(line) for line in lines]
        yield f"setblock {x} 64 16 minecraft:spruce_sign[rotation=8]{{front_text:{{messages:{json.dumps(lines)},has_glowing_text:1b}}}}"
        for i, item in enumerate(kit["items"]):
            yield f"item replace block {x} 64 17 container.{i} with {item}"


def build(runtime, output, version, loader, java, checkout, work_dir=None, replacement=None, profile=None,
          selected=None, stations=None, neoforge_version=None, exercise=None):
    mods = inventory(runtime, loader)
    exclude = set()
    if selected is not None:
        mods, exclude = select_mods(mods, selected)
    # Only filter the disposable server copy. The source runtime stays intact.
    policy = integration_policy()
    unsupported = set(policy["providerTargets"]) - supported_providers(policy, f"{version}-{loader}")
    omitted = {file for mod, file in mods.items() if mod in unsupported}
    if omitted.intersection(file for mod, file in mods.items() if mod in OWNED):
        raise ValueError("Cannot separate a standalone mod from an unavailable provider")
    exclude.update(omitted)
    mods = {mod: file for mod, file in mods.items() if file not in omitted}
    # The Frenchies profile can include companion jars as dependencies.
    if profile and stations is None:
        stations = ["frenchies"]
    recipe = resolve(version, loader, mods, stations, exercise)
    if neoforge_version is not None:
        if loader != "neoforge" or not re.fullmatch(r"\d+\.\d+\.\d+", neoforge_version):
            raise ValueError("Supply an exact NeoForge loader version")
        if not (runtime / world_recipe.neoforge_args(neoforge_version)).is_file():
            raise ValueError(f"Use a configured NeoForge {neoforge_version} server runtime")
        recipe["loaderVersion"] = neoforge_version
    import workbench_java
    java = workbench_java.executable(version, java)
    if recipe["create"] == "native":
        with (runtime / "mods" / mods["create"]).open("rb") as stream:
            if hashlib.file_digest(stream, "sha512").hexdigest() != recipe["createSha512"]:
                raise ValueError("Use the pinned official Create 6.0.10 jar for Minecraft 1.21.1")
    if loader == "fabric":
        loaders = list((runtime / "libraries/net/fabricmc/fabric-loader").glob("*/fabric-loader-*.jar"))
        if len(loaders) != 1:
            raise ValueError("Use a dedicated Fabric runtime with one loader")
        recipe["loaderVersion"] = loaders[0].parent.name
    adapter = None
    if "frenchies" in recipe["stations"]:
        folder = checkout.resolve() / "scripts/field_day"
        sys.path.insert(0, str(folder))
        import build_world as adapter
        adapter.configure(recipe, profile)
        if profile:
            if exercise is not None:
                raise ValueError("Select exercises only for standalone Practice Worlds")
            recipe.pop("practice", None)
            recipe["spawn"] = json.loads(LAYOUT.read_text(encoding="utf8"))["spawn"]
        elif "practice" in recipe:
            recipe["name"] = recipe["practice"]["name"]
    for key, kit in recipe["kits"].items():
        recipe["checks"][key] = " ".join(
            f"if items block {kit['x']} 64 17 container.{i} {item.split()[0]}"
            for i, item in enumerate(kit["items"]))
        for plot in kit["plots"]:
            start = " ".join(plot["bounds"].split()[:3])
            recipe["checks"][key] += f" if block {start} {plot['block']}"
    if recipe["kits"]:
        recipe["functions"].append("practice:kits")
        recipe["buildOnly"].append("kits.mcfunction")

    def prepare(pack, r):
        if adapter:
            adapter.prepare(pack, r)
        else:
            pack.mkdir(parents=True)
            fmt = r["format"]
            formats = {"pack_format": fmt} if isinstance(fmt, int) else {"min_format": fmt, "max_format": fmt}
            (pack / "pack.mcmeta").write_text(json.dumps({"pack": dict(formats, description="Practice Worlds")}))
        if r["kits"]:
            path = pack / "data/practice/function"
            path.mkdir(parents=True)
            (path / "kits.mcfunction").write_text("\n".join(kit_commands(r)) + "\n", encoding="utf8")
        if "practice" in r:
            practice.prepare(pack, r)

    def setup(send, probe, r):
        if adapter:
            adapter.setup(send, probe, r)
        else:
            send("forceload add -16 0 16 32")
            probe("execute if loaded -8 64 17 if loaded 8 64 17", "kits-loaded")
            spawn = " ".join(map(str, r["spawn"]))
            send(f"setworldspawn {spawn} 0" + ("" if version == "1.21.1" else " 0"))
            send("gamerule " + ("spawnRadius" if version == "1.21.1" else "minecraft:respawn_radius") + " 0")
        if "practice" in r:
            practice.load(send, probe, r)

    def verify(send, probe, r):
        if adapter:
            adapter.verify(send, probe, r)
        if "practice" in r:
            practice.verify(send, probe, r)

    print(f"Building {version} {loader} with Create {recipe['create']} and mods {sorted(mods)}")
    world_recipe.build(recipe, runtime, output, prepare, setup, verify, java=java,
                       work_dir=work_dir, replacement=replacement, exclude=exclude)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("runtime", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--minecraft", required=True)
    cli.add_argument("--loader", required=True, choices=["fabric", "neoforge"])
    cli.add_argument("--java", default="java")
    cli.add_argument("--work-dir", type=Path)
    cli.add_argument("--frenchies", type=Path, default=WORKSPACE.parent / "frenchies/main")
    cli.add_argument("--mods", nargs="+", choices=sorted(OWNED), help="Subset of installed first-party mods to include")
    cli.add_argument("--stations", nargs="+", choices=sorted(OWNED), help="Build only these mods' test areas")
    cli.add_argument("--exercise", help="Initial standalone station ID, with its own spawn and starter hotbar")
    cli.add_argument("--neoforge-version", help="Exact NeoForge patch in the configured server")
    cli.add_argument("--replace-jar", type=Path, help="Replace the selected mod in the private copy")
    args = cli.parse_args()
    replacement = None
    if args.replace_jar:
        installed = inventory(args.runtime, args.loader)
        if len(args.mods or []) != 1 or set(installed) != set(args.mods):
            cli.error("Use a standalone server containing only the selected mod with --replace-jar")
        mod = args.mods[0]
        from playtest.sync_jar import mod_ids
        if mod_ids(args.replace_jar, args.loader) != {mod}:
            cli.error("Replacement JAR must contain exactly the selected mod")
        replacement = installed[mod], args.replace_jar
    build(args.runtime, args.output, args.minecraft, args.loader, args.java, args.frenchies, args.work_dir,
          selected=args.mods, stations=args.stations, replacement=replacement, neoforge_version=args.neoforge_version,
          exercise=args.exercise)

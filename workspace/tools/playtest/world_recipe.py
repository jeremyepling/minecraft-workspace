"""Rebuildable Minecraft test saves. Recipes own their datapack and specialized checks."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile

OWNED = {"hammer", "block_and_brush", "florafauna", "frenchies"}

def server_properties(recipe):
    seed, name = recipe["seed"], recipe["name"]
    terrain = {
        "biome": "minecraft:plains", "features": False, "lakes": False,
        "layers": [
            {"block": "minecraft:bedrock", "height": 1},
            {"block": "minecraft:stone", "height": 123},
            {"block": "minecraft:dirt", "height": 3},
            {"block": "minecraft:grass_block", "height": 1},
        ],
        "structure_overrides": ["minecraft:villages"],
    }
    terrain = recipe.get("terrain", terrain)
    return "\n".join([
        "server-ip=127.0.0.1", "server-port=0", "online-mode=false", "view-distance=3",
        "enable-command-block=true", "simulation-distance=3", "spawn-protection=0", "pause-when-empty-seconds=-1",
        "gamemode=creative", "difficulty=easy", f"level-seed={seed}", "level-type=minecraft:flat",
        f"level-name={name}", "generator-settings=" + json.dumps(terrain, separators=(",", ":")), "",
    ])

def neoforge_args(version):
    args_name = "win_args.txt" if os.name == "nt" else "unix_args.txt"
    return f"libraries/net/neoforged/neoforge/{version}/{args_name}"


def run_server(server, java, recipe, setup, verify, *, observe=None):
    launch = (["-jar", "fabric-server-launch.jar"] if recipe["loader"] == "fabric"
              else ["@" + neoforge_args(recipe["loaderVersion"])])
    process = subprocess.Popen(
        [java, "-Xmx2G", *launch, "nogui"], cwd=server,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf8", errors="replace",
    )
    lines = queue.Queue()
    def read_log():
        for line in process.stdout:
            lines.put(line.rstrip())
        lines.put(None)
    threading.Thread(target=read_log, daemon=True).start()

    def send(command):
        process.stdin.write(command + "\n")
        process.stdin.flush()

    def wait_for(marker, timeout=180):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = lines.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                break
            if line is None:
                raise RuntimeError("Server exited. See " + str(server / "logs/latest.log"))
            if "Starting minecraft server version " in line and line.split()[-1] != recipe["minecraft"]:
                raise RuntimeError("Unexpected Minecraft version: " + line)
            if "Failed to load function " in line:
                raise RuntimeError(line + " " + str(lines.get(timeout=5)))
            if "ERROR]" in line and "Yggdrasil" not in line:
                print(line, flush=True)
            if marker in line:
                return line
        raise TimeoutError("Timed out waiting for " + marker)

    def probe(command, marker):
        print("Checking", marker, flush=True)
        for _ in range(20):
            send(command + " run say " + marker)
            try:
                wait_for("[Server] " + marker, 2)
                return
            except TimeoutError:
                continue
        raise RuntimeError("World readback failed for " + marker)

    try:
        wait_for('For help, type "help"')
        send("say world-ready")
        wait_for("[Server] world-ready")
        setup(send, probe, recipe)
        for entry in recipe["functions"]:
            send("function " + entry)
        for label, condition in recipe.get("checks", {}).items():
            probe("execute " + condition, label)
        verify(send, probe, recipe)
        if observe:
            observe(process.pid, send, wait_for)
        for dim in ["overworld", "the_nether", "the_end"]:
            send(f"execute in minecraft:{dim} run forceload remove all")
        send("save-all flush")
        wait_for("Saved the game")
        send("stop")
        if process.wait(timeout=90):
            raise RuntimeError("Server exited with an error")
    finally:
        if process.poll() is None:
            try:
                send("stop")
                process.wait(timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()

def export_world(world, output, recipe):
    omit = set(recipe.get("buildOnly", []))
    # A dedicated server saves a Creative world with commands disabled in singleplayer.
    # Switch the existing BYTE tag after shutdown so the player's recovery shortcuts work.
    level = world / "level.dat"
    raw = gzip.decompress(level.read_bytes())
    disabled = b"\x01\x00\x0dallowCommands\x00"
    if raw.count(disabled) != 1:
        raise ValueError("Expected one Minecraft allowCommands byte")
    level.write_bytes(gzip.compress(raw.replace(disabled, disabled[:-1] + b"\x01"), mtime=0))
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        archive.writestr(world.name + "/world-recipe.json", json.dumps(recipe, indent=2))
        for file in sorted(world.rglob("*")):
            if file.is_file() and file.name not in omit | {"session.lock", "level.dat_old"}:
                archive.write(file, file.relative_to(world.parent))
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("World archive failed its CRC check")

def build(recipe, runtime, output, prepare, setup, verify, *, java="java", work_dir=None, replacement=None, exclude=()):
    """Build from a local runtime without copying saves, operator lists or account data."""
    if recipe["schemaVersion"] != 1 or recipe["loader"] not in ("fabric", "neoforge"):
        raise ValueError("Expected a version 1 Minecraft recipe")
    for key in ("id", "name", "loaderVersion"):
        value = recipe[key]
        if "/" in value or "\\" in value or ":" in value or not value or value in (".", "..") or Path(value).name != value or not value.isprintable():
            raise ValueError(f"Invalid {key}")
    runtime, output = runtime.resolve(), output.resolve()
    if output.exists():
        raise FileExistsError(output)
    if "eula=true" not in (runtime / "eula.txt").read_text().splitlines():
        raise ValueError("Use a configured server with its EULA already accepted")
    output.parent.mkdir(parents=True, exist_ok=True)
    server = Path(tempfile.mkdtemp(prefix="world-", dir=work_dir))
    print("Private server", server, flush=True)
    for folder in ("libraries", "mods"):
        ignore = shutil.ignore_patterns(*exclude) if folder == "mods" and exclude else None
        shutil.copytree(runtime / folder, server / folder, ignore=ignore)
    if recipe["loader"] == "fabric":
        for jar in ("fabric-server-launch.jar", "server.jar"):
            shutil.copyfile(runtime / jar, server / jar)
    mods = server / "mods"
    if replacement:
        pattern, source = replacement
        old = [jar for jar in mods.glob("*.jar") if jar.match(pattern)]
        if len(old) != 1 or not source.is_file():
            raise ValueError(f"Expected one installed {pattern} and one replacement")
        old[0].unlink()
        shutil.copyfile(source, mods / source.name)
    for pattern in recipe["jars"]:
        if sum(jar.match(pattern) for jar in mods.glob("*.jar")) != 1:
            raise ValueError(f"Expected exactly one provider matching {pattern}")
    shutil.copyfile(runtime / "eula.txt", server / "eula.txt")
    (server / "server.properties").write_text(server_properties(recipe), encoding="utf8")
    world = server / recipe["name"]
    prepare(world / "datapacks" / recipe["id"], recipe)
    hashes = {}
    for jar in sorted(mods.glob("*.jar")):
        with jar.open("rb") as f:
            hashes[jar.name] = hashlib.file_digest(f, "sha512").hexdigest()
    run_server(server, java, recipe, setup, verify)
    export_world(world, output, dict(recipe, installedJars=sorted(hashes), jarSha512=hashes))
    print("Verified world", output)


def copy_world(archive, destination, minecraft, loader, mods=None, stations=None):
    """Unpack a clean session only. Never overwrite a save or follow archive paths outside it."""
    with zipfile.ZipFile(archive) as source:
        manifests = [n for n in source.namelist() if n.endswith("/world-recipe.json")]
        if len(manifests) != 1:
            raise ValueError("Expected one world recipe")
        recipe = json.loads(source.read(manifests[0]))
        if recipe.get("schemaVersion") != 1 or (recipe["minecraft"], recipe["loader"]) != (minecraft, loader):
            raise ValueError("Build a matching world for this target")
        if mods is not None:
            expected = set(mods)
            actual = set(recipe.get("mods", []))
            if loader == "fabric":
                actual.discard("fabric-api")
            if actual != expected:
                raise ValueError(f"Baseline contains {sorted(actual)}, expected {sorted(expected)}")
        # Before station selection existed every installed first-party mod contributed its area.
        installed = OWNED.intersection(recipe.get("mods", []))
        areas = set(recipe.get("stations", installed))
        if not areas <= installed:
            raise ValueError("Stations require matching installed mods")
        if stations is None and mods is not None:
            stations = OWNED.intersection(mods)
        if stations is not None and (not areas or set(stations) != areas):
            raise ValueError(f"Baseline stations are {sorted(areas)}, expected {sorted(stations)}")
        root = recipe["name"] + "/"
        if root + "level.dat" not in source.namelist():
            raise ValueError("Missing level.dat")
        members = []
        for name in source.namelist():
            relative = name.removeprefix(root)
            if name == relative or any(part in ("", ".", "..") for part in relative.split("/")) or "\\" in name or ":" in name:
                raise ValueError(f"Unsafe archive path {name}")
            members.append((name, relative))
        destination.mkdir(parents=True, exist_ok=False)
        for name, relative in members:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(name) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Create a disposable copy of a verified test world")
    cli.add_argument("archive", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--minecraft", required=True)
    cli.add_argument("--loader", required=True)
    cli.add_argument("--mods", nargs="+", help="Require exactly these mod IDs apart from Fabric API")
    cli.add_argument("--stations", nargs="+", choices=sorted(OWNED))
    args = cli.parse_args()
    copy_world(args.archive, args.destination, args.minecraft, args.loader, args.mods, args.stations)

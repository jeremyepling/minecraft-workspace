"""Run a pinned Workbench jar through two dedicated-server processes on one private world."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid
import zipfile

from playtest import field_day, persistence_cases, two_player, world_recipe
import workbench as wb
import workbench_queue as queue
from workbench_evidence import digest, record

TARGET = "26.3-fabric"
MODS = {"hammer": "hammer", "builders-workshop": "block_and_brush", "florafauna": "florafauna"}


def pinned(source, *, benchmark=False):
    spec = source["spec"]
    allowed = {**MODS, "frenchies": "frenchies"} if benchmark else MODS
    if (source["state"] != "PASS" or spec["kind"] != "parity" or spec["dirty"]
            or spec["mod"] not in allowed or spec["modId"] != allowed[spec["mod"]]
            or TARGET not in source.get("artifacts", {})):
        raise ValueError("Choose a clean passing 26.3 Fabric parity job for a supported mod")
    jar = source["artifacts"][TARGET]
    if not re.fullmatch(spec["modId"] + r"-26\.3-fabric-\d+\.\d+\.\d+\.jar", jar["name"]):
        raise ValueError("Unexpected build filename")
    return spec, jar


def prepare(server, spec, jar):
    runtime = wb.HOME / "manual-playtests/frenchies-field-day/fabric"
    if "eula=true" not in (runtime / "eula.txt").read_text().splitlines():
        raise ValueError("Use a configured Field Day Fabric runtime")
    api = field_day.inventory(runtime, "fabric")["fabric-api"]
    for name in ("server.jar", "fabric-server-launch.jar", "eula.txt"):
        shutil.copyfile(runtime / name, server / name)
    shutil.copytree(runtime / "libraries", server / "libraries")
    mods = server / "mods"
    mods.mkdir()
    shutil.copyfile(runtime / "mods" / api, mods / api)
    dest = mods / jar["name"]
    shutil.copyfile(queue.artifact_path(jar["sha512"]), dest)
    if digest(dest, "sha512") != jar["sha512"] or field_day.inventory(server, "fabric") != {
            spec["modId"]: dest.name, "fabric-api": api}:
        raise ValueError("Artifact identity or digest mismatch")
    return expected_runtime(server, spec["modId"], jar, api)


def expected_runtime(server, mod_id, jar, api):
    with zipfile.ZipFile(server / "mods" / api) as z:
        api_version = json.loads(z.read("fabric.mod.json"))["version"]
    loaders = list((server / "libraries/net/fabricmc/fabric-loader").glob("*/fabric-loader-*.jar"))
    if len(loaders) != 1:
        raise ValueError("Expected exactly one Fabric Loader")
    expected = {"fabric-api": api_version, "minecraft": "26.3", "fabricloader": loaders[0].parent.name, "java": "25"}
    if jar:
        expected[mod_id] = Path(jar["name"]).stem.split("-")[-1]
    return expected


def hashes(server):
    return {p.name: digest(p, "sha512") for p in (server / "mods").glob("*.jar")}


# The first published practice saves (29cbe37) used the entire catalog as a cache
# input. Preserve those keys for unchanged worlds, including their on-disk progress.
# New or edited specs use their own digest so another world's kit cannot retire a save.
ORIGINAL_WORLDS = {
    "hammer": "9befe1c4ca65d0fe5053811ef8d36de73c820fbe44b823fb04530ef2e9c6a88f",
    "block_and_brush": "f2a909f3f7601909cd9276551bcd811f5d0e934fe58aeaa4bd9131852b86fae6",
    "frenchies": "13de89a51b07bbd6fccec95cb6fb0cbf60110d61c7dbd12c568fafe0719b44db",
    "florafauna": "9f9d66744f548b297f2a29be20d586d3c9266a107790d1206e1233a548173a51",
}
ORIGINAL_CATALOG = {
    "sha256": "af3e88a4cbb56ecd68fb9d33c72fecb74c1194288a7d772525e2215c21b5d2b4",
    "sha512": ("159f1f709d7b8754686ed5f5eae403e0a026e2491de90401685976de15eb1273"
               "a22856905bbf8a35f1811cae5db86fecbe6d62551081791afe2191990947055a"),
}


def station_digest(mod_id, algorithm="sha256"):
    from playtest import practice
    spec = json.dumps(practice.world(mod_id), sort_keys=True).encode()
    if hashlib.sha256(spec).hexdigest() == ORIGINAL_WORLDS.get(mod_id):
        return ORIGINAL_CATALOG[algorithm]
    return hashlib.new(algorithm, spec).hexdigest()


def cache_path(server, mod_id, expected, jars, checkout=None):
    # The legacy local archives predate station and jar hashes. Cache a verified
    # standalone archive per runtime, jar pair and kit definition instead.
    from playtest import practice
    inputs = dict(loaded=expected, jars=jars, layout=digest(field_day.LAYOUT),
                  stations=station_digest(mod_id), exercises=digest(Path(practice.__file__)),
                  generator=digest(Path(field_day.__file__)), exporter=digest(Path(world_recipe.__file__)),
                  server=digest(server / "server.jar"), launcher=digest(server / "fabric-server-launch.jar"))
    if checkout:
        inputs["adapter"] = adapter_digest(checkout)
    key = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return wb.DATA / "baselines" / mod_id / key / "baseline.zip"


def baseline(server, mod_id, expected, jars, checkout=None):
    archive = cache_path(server, mod_id, expected, jars, checkout)
    archive.parent.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        staging = server.parent / "export"
        staging.mkdir()
        temporary = staging / "baseline.zip"
        field_day.build(server, temporary, "26.3", "fabric", "java", checkout,
                        work_dir=server.parent, selected=[mod_id])
        (staging / "sha512").write_text(digest(temporary, "sha512"))
        # A nonempty cache directory cannot be overwritten by a concurrent builder.
        try:
            staging.rename(archive.parent)
        except OSError:
            if not archive.is_file():
                raise
    if digest(archive, "sha512") != (archive.parent / "sha512").read_text():
        raise ValueError("Cached Field Day baseline was modified")
    return archive


def adapter_digest(checkout):
    scripts = checkout / "scripts"
    files = [scripts / "provider_matrix.py", *sorted((scripts / "field_day").rglob("*"))]
    files += [checkout / "gradle/providers.json", checkout / ".github/mod-ci.json"]
    return {p.relative_to(checkout).as_posix(): digest(p) for p in files
            if p.is_file() and "__pycache__" not in p.parts}


def runtime_check(log, expected):
    entries = re.findall(r"(?m)^[ \t]+- ([\w-]+) (\S+)$", log)
    if len(entries) != len(expected) or dict(entries) != expected:
        raise ValueError("Loaded Minecraft, Java, Fabric Loader, API or mod versions differ")


def exercise(server, recipe, scenario, number, token, state):
    def setup(send, probe, _):
        def check(label, condition):
            state["at"] = label
            probe("execute " + condition, f"wb-{token}-{number}-{label}")
        send("forceload add -16 0 16 32")
        check("ready", "if loaded -8 64 17 if loaded 10 64 22")
        if number == 1:
            for label, test in scenario["pre"].items():
                check("pre-" + label, test)
            for command in scenario["setup"]:
                send(command)
        for label, test in scenario["checks"].items():
            check(label, test)
        state["at"] = "shutdown"

    # Never replay the builder's functions. They can restock a barrel.
    world_recipe.run_server(server, "java", dict(recipe, functions=[], checks={}), setup, lambda *_: None)


def run(source, two_players=False):
    with wb.database(readonly=True) as con:
        job = queue.build_source(con, source)
    spec, jar = pinned(job)
    token = uuid.uuid4().hex
    mod, mod_id = spec["mod"], spec["modId"]
    scenario = two_player.CASES[mod] if two_players else persistence_cases.case(mod, token)
    root = wb.DATA / "restarts" / token
    server = root / "server"
    server.mkdir(parents=True)
    print("Private run", root, flush=True)
    expected = prepare(server, spec, jar)
    jars = hashes(server)
    archive = baseline(server, mod_id, expected, jars)
    before = digest(archive, "sha512")
    from playtest import practice
    world = server / practice.world(mod_id)["name"]
    world_recipe.copy_world(archive, world, "26.3", "fabric", [mod_id], [mod_id])
    recipe = json.loads((world / "world-recipe.json").read_bytes())
    if (recipe["name"] != world.name or recipe["id"] != "field-day" or recipe["seed"] != 7723119
            or recipe["loaderVersion"] != expected["fabricloader"] or recipe.get("jarSha512") != jars
            or recipe.get("stations") != [mod_id] or set(recipe["mods"]) != {mod_id, "fabric-api"}):
        raise ValueError("Stale Field Day baseline")
    (server / "server.properties").write_text(world_recipe.server_properties(recipe), encoding="utf8")
    if two_players:
        # Install the probe only on the disposable copy, never during baseline generation.
        fixture = two_player.build(server, mod)
        expected = dict(expected, workbench_probe=two_player.VERSION)
        jars = hashes(server)
    else:
        fixture = digest(Path(persistence_cases.__file__))
    data = dict(mod=mod, modId=mod_id, target=TARGET, source=source, run=token,
                revision=spec["revision"], branch=spec["branch"], players=2 if two_players else 0,
                scenario="field-day-two-player" if two_players else "field-day-station",
                title=scenario["title"], assertions=list(scenario["checks"]), phases=[], loaded=expected,
                archiveSha512=before, jars=jars, fixture=fixture,
                path=root.relative_to(wb.HOME).as_posix())
    for number in (1, 2):
        state = {"at": "startup"}
        log = root / f"phase-{number}.log"
        try:
            try:
                details = {}
                if two_players:
                    details = two_player.exercise(server, recipe, scenario, number, token, state)
                else:
                    exercise(server, recipe, scenario, number, token, state)
            finally:
                latest = server / "logs/latest.log"
                if latest.is_file():
                    latest.replace(log)
            state["at"] = "runtime"
            runtime_check(log.read_text(encoding="utf8", errors="replace"), expected)
            if hashes(server) != jars or digest(archive, "sha512") != before:
                raise ValueError("Runtime or archive changed")
            data["phases"].append(dict(phase=number, log=digest(log), level=digest(world / "level.dat"), **details))
        except Exception as exc:
            failure = f"Phase {number} failed at {state['at']}"
            record("restart", dict(data, outcome="FAIL", failure=failure, failurePhase=number,
                                   error=type(exc).__name__, failedLog=digest(log) if log.exists() else None), token)
            raise
    return record("restart", dict(data, outcome="PASS"), token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Passing Workbench parity queue ID")
    parser.add_argument("--two-players", action="store_true", help="Run two embedded Survival players across a restart")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.two_players), indent=2))

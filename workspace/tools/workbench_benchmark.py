"""Controlled 26.3 Fabric station workload on a disposable, verified Field Day copy."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import statistics
import subprocess
import time
import uuid

from playtest import world_recipe, field_day
import workbench as wb
import workbench_queue as queue
import workbench_persistence as stations
from workbench_evidence import digest, record

WARMUP, WINDOWS, TICKS = 2, 10, 500


def source_digest(path):
    return hashlib.sha256(Path(path).read_text(encoding="utf8").encode()).hexdigest()


def heap_mib(output):
    headers, values = [line.split() for line in output.splitlines() if line.strip()]
    fields = dict(zip(headers, values, strict=True))
    # jstat -gc reports KiB for the two survivor spaces, eden and old generation.
    used = [float(fields[k]) for k in ("S0U", "S1U", "EU", "OU")]
    if any(not math.isfinite(x) or x < 0 for x in used) or sum(used) <= 0:
        raise ValueError("Invalid JVM heap counters")
    return round(sum(used) / 1024, 3)


def measure(pid, send, wait):
    results = []
    for _ in range(WARMUP + WINDOWS):
        send(f"tick sprint {TICKS}t")
        line = wait("Sprint completed with ")
        match = re.search(r"Sprint completed with (\d+) ticks per second", line)
        if not match or int(match[1]) <= 0:
            raise ValueError("Missing server sprint rate")
        used = heap_mib(subprocess.check_output(["jstat", "-gc", str(pid)], text=True, timeout=15))
        start = time.perf_counter()
        send("save-all flush")
        wait("Saved the game")
        results.append(dict(tickMs=round(1000 / int(match[1]), 6), heapMiB=used,
                            flushMs=round(1000 * (time.perf_counter() - start), 3)))
    return results[WARMUP:]


def run(source):
    with wb.database(readonly=True) as con:
        job = queue.build_source(con, source)
    spec, jar = stations.pinned(job, benchmark=True)
    mod, mod_id = spec["mod"], spec["modId"]
    token = uuid.uuid4().hex
    root = wb.DATA / "benchmarks" / token
    server = root / "server"
    server.mkdir(parents=True)
    print("Private benchmark", root, flush=True)
    loaded = stations.prepare(server, spec, jar)
    jars = stations.hashes(server)
    checkout = None
    if mod == "frenchies":
        queue.assert_pinned(spec)
        checkout = Path(spec["checkout"])
    archive = stations.baseline(server, mod_id, loaded, jars, checkout)
    before = digest(archive, "sha512")
    world = server / "Field Day"
    world_recipe.copy_world(archive, world, "26.3", "fabric", [mod_id], [mod_id])
    recipe = json.loads((world / "world-recipe.json").read_bytes())
    if (recipe["seed"] != 7723119 or recipe.get("jarSha512") != jars
            or recipe["loaderVersion"] != loaded["fabricloader"] or recipe["stations"] != [mod_id]):
        raise ValueError("Stale Field Day world")
    # Keep the local directory name constant, including for the Frenchies Open Yard.
    recipe.update(name=world.name, functions=[], checks={})
    (server / "server.properties").write_text(world_recipe.server_properties(recipe), encoding="utf8")

    def setup(send, probe, _):
        if checkout:
            send("forceload add -16 -48 32 0")
            probe("execute if block 4 64 -36 frenchies:agility_hurdle", "hurdle-ready")
        else:
            send("forceload add -16 0 16 32")
            x = recipe["kits"][mod_id]["x"]
            probe(f"execute if block {x} 64 17 minecraft:barrel", "station-ready")
            case = stations.persistence_cases.case(mod, "1234567890abcdef1234567890abcdef")
            for cmd in case["setup"]:
                send(cmd)
            for name, condition in case["checks"].items():
                probe("execute " + condition, "bench-" + name)

    samples = []
    world_recipe.run_server(server, "java", recipe, setup, lambda *_: None,
                            observe=lambda *args: samples.extend(measure(*args)))
    log = server / "logs/latest.log"
    stations.runtime_check(log.read_text(encoding="utf8", errors="replace"), loaded)
    if checkout:
        queue.assert_pinned(spec)
    if len(samples) != WINDOWS or stations.hashes(server) != jars or digest(archive, "sha512") != before:
        raise ValueError("Incomplete samples or modified input")
    # Match recipe and provider inputs across mod builds, never the mod's own version.
    context = dict(host=platform.node(), java=subprocess.check_output(
        ["java", "-version"], stderr=subprocess.STDOUT, text=True).strip(),
        providers={k: v for k, v in loaded.items() if k != mod_id},
        jars={k: v for k, v in jars.items() if k != jar["name"]},
        server=digest(server / "server.jar"), launcher=digest(server / "fabric-server-launch.jar"),
        recipe=digest(field_day.LAYOUT), generator=digest(Path(field_day.__file__)),
        harness=source_digest(world_recipe.__file__), fixture=source_digest(__file__),
        adapter=stations.adapter_digest(checkout) if checkout else digest(Path(stations.persistence_cases.__file__)),
        warmup=WARMUP, windows=WINDOWS, ticks=TICKS)
    metrics = {k: statistics.median(r[k] for r in samples) for k in samples[0]}
    return record("benchmark", dict(mod=mod, target=stations.TARGET, revision=spec["revision"],
                  source=source, run=token, setup=context, metrics=metrics, samples=samples,
                  loaded=loaded, jar=jar["sha512"], archiveSha512=before, log=digest(log),
                  scenario="field-day-sprint", players=0), token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    result = run(parser.parse_args().source)
    print(json.dumps(dict(id=result["id"], metrics=result["metrics"])))
    from workbench_regression import evaluate
    print(json.dumps(evaluate(result["id"])))

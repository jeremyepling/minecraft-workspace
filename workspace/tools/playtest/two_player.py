"""Two embedded Survival players on a private 26.3 Fabric server."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile

from . import field_day, world_recipe

VERSION = "1.0.0"
CASES = {
    "hammer": dict(title="Exchange Resonant Hammers and cycle the restored mode",
                   entry="workbench.Hammer", checks=["pickup", "mode-and-charge", "independent-cycle"]),
    "builders-workshop": dict(title="Exchange Paintbrushes and delete one restored palette",
                              entry="net.j40climb.mallet.Workshop", checks=["pickup", "preset", "independent-delete"]),
    "florafauna": dict(title="Refuse a stranger and recover the owner's saved Husk once",
                       entry="workbench.Flora", checks=["marker-before-login", "owner-and-stock", "refusal", "recover-once"]),
}


def build(server, mod):
    """Compile only the selected adapter against the actual server bundle, API and pinned mod."""
    entry = CASES[mod]["entry"]
    src = Path(__file__).with_name("two_player_java")
    files = [src / "TwoPlayers.java", src / (entry.split(".")[-1] + ".java")]
    if mod != "florafauna":
        files.append(src / "Exchange.java")
    mods = server / "mods"
    api = field_day.inventory(server, "fabric")["fabric-api"]
    loader, = (server / "libraries/net/fabricmc/fabric-loader").glob("*/fabric-loader-*.jar")
    with tempfile.TemporaryDirectory(dir=server.parent) as temp:
        work = Path(temp)
        deps, classes = work / "deps", work / "classes"
        deps.mkdir()
        classes.mkdir()
        for bundle, prefix in [(server / "server.jar", "META-INF/libraries/"), (mods / api, "META-INF/jars/")]:
            with zipfile.ZipFile(bundle) as z:
                for name in z.namelist():
                    if name.endswith(".jar") and (name.startswith(prefix) or name == "META-INF/versions/26.3/server-26.3.jar"):
                        with z.open(name) as source, (deps / Path(name).name).open("xb") as dest:
                            shutil.copyfileobj(source, dest)
        classpath = os.pathsep.join(map(str, [deps / "*", loader, mods / "*"]))
        subprocess.run(["javac", "-proc:none", "--release", "25", "-cp", classpath, "-d", classes, *files],
                       check=True, timeout=90)
        metadata = dict(schemaVersion=1, id="workbench_probe", version=VERSION,
                        environment="server", entrypoints={"server": [entry]})
        with zipfile.ZipFile(mods / "workbench_probe.jar", "x") as probe:
            probe.writestr("fabric.mod.json", json.dumps(metadata))
            for file in classes.rglob("*.class"):
                probe.write(file, file.relative_to(classes))
    return hashlib.sha256(b"".join(p.read_bytes() for p in [Path(__file__), *files])).hexdigest()


def exercise(server, recipe, scenario, number, token, state):
    # Stable profiles, reversed login order on reopen. No inventories or serialized
    # item data are passed to the server. Vanilla's PrepareSpawnTask reads both.
    ids = [str(uuid.uuid5(uuid.UUID(hex=token), name)) for name in ("FieldA", "FieldB")]
    result = server / f"phase-{number}.result"
    if result.exists():
        raise ValueError("Stale two-player result")
    (server / "probe.txt").write_text("\n".join([token, str(number), *ids]), encoding="utf8")

    def wait(send, probe, _):
        state["at"] = "two-player"
        deadline = time.monotonic() + 90
        while not result.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("Missing two-player result")
            time.sleep(0.1)
        line = result.read_text(encoding="utf8")
        order = ids if number == 1 else ids[::-1]
        if line != " ".join(["PASS", token, str(number), scenario["entry"], *order]):
            state["at"] = line[:160] if line.startswith("FAIL ") else "invalid two-player result"
            raise ValueError(state["at"])
        state["at"] = "shutdown"

    world_recipe.run_server(server, "java", dict(recipe, functions=[], checks={}), wait, lambda *_: None)
    return dict(joinOrder=ids if number == 1 else ids[::-1], result=hashlib.sha256(result.read_bytes()).hexdigest())

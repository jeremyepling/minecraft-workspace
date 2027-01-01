"""Guarded, disposable 1.21.1 NeoForge Practice World interaction and rejoin fixture."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import workbench_fixtures as fixtures
import workbench_java
from playtest import practice, sync_jar, world_recipe


def compile_probe(server, java):
    # Compile against this server's patched classes before its bundled vanilla classes.
    jars = sorted((server / "libraries").rglob("*.jar"), key=lambda p: (not p.name.endswith("-srg.jar"), str(p)))
    classes = server / "classes"
    classes.mkdir()
    args = server / "javac.args"
    classpath = os.pathsep.join(p.as_posix() for p in jars)
    args.write_text(f'-proc:none\n--release\n21\n-cp\n"{classpath}"\n-d\n"{classes.as_posix()}"\n'
                    f'"{(HERE / "Probe.java").as_posix()}"\n', encoding="utf8")
    subprocess.run([Path(java).with_name("javac" + workbench_java.EXE), "@" + str(args)],
                   cwd=server, check=True, timeout=90)
    with zipfile.ZipFile(server / "mods/practice_probe.jar", "x", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("META-INF/neoforge.mods.toml", """modLoader="javafml"
loaderVersion="[4,)"
license="MIT"
[[mods]]
modId="practice_probe"
version="1.0.0"
displayName="Practice verification probe"
""")
        for file in classes.rglob("*.class"):
            archive.write(file, file.relative_to(classes))


def settings(spec):
    stations = spec["stations"]
    start = next(i for i, s in enumerate(stations) if s["id"] == spec["exercise"])
    rows = [f"stations={len(stations)}"]
    for i, station in enumerate(stations[start:] + stations[:start]):
        rows.append(f"origin{i}=" + ",".join(map(str, station["origin"])))
        for j, item in enumerate(practice.stock(station)):
            rows.append(f"stock{i}_{j}={item}")
        for dx, lines in practice.signs(station).items():
            for j, text in enumerate(lines):
                rows.append(f"sign{i}_{dx}_{j}={text}")
        if i == 0:
            rows.extend(f"kit{j}={item}" for j, item in enumerate(station["kit"]))
    return "\n".join(rows) + "\n"


def run(runtime, archive, jar, work_dir):
    recipe = fixtures.read_archive(archive)
    version = recipe["loaderVersion"]
    if (not re.fullmatch(r"21\.1\.\d+", version) or not (runtime / world_recipe.neoforge_args(version)).is_file()
            or "eula=true" not in (runtime / "eula.txt").read_text().splitlines()):
        raise ValueError("Use the matching configured NeoForge server with its existing accepted EULA")
    mod_id, = sync_jar.mod_ids(jar, "neoforge")
    if mod_id not in world_recipe.OWNED:
        raise ValueError("Use a standalone mod JAR")
    pinned = dict(name=sync_jar.pack_filename(jar, "1.21.1", "neoforge"), sha512=sync_jar.digest(jar))
    errors = list(fixtures.differences(recipe, "1.21.1-neoforge", mod_id, pinned, version))
    if errors:
        raise ValueError(", ".join(errors))
    java = workbench_java.executable("1.21.1")
    server = Path(tempfile.mkdtemp(dir=work_dir, prefix="practice-probe-")).resolve()
    print("Private server", server, flush=True)
    world_recipe.copy_world(archive, server / recipe["name"], "1.21.1", "neoforge", [mod_id], [mod_id])
    shutil.copytree(runtime / "libraries", server / "libraries")
    shutil.copyfile(runtime / "eula.txt", server / "eula.txt")
    (server / "mods").mkdir()
    mod = server / "mods" / pinned["name"]
    shutil.copyfile(jar, mod)
    if sync_jar.digest(mod) != pinned["sha512"]:
        raise ValueError("Mod changed during preparation")
    compile_probe(server, java)
    (server / "probe.properties").write_text(settings(recipe["practice"]), encoding="ascii")
    (server / "server.properties").write_text(world_recipe.server_properties(recipe), encoding="utf8")

    def wait(send, probe, r):
        practice.load(send, probe, r)
        deadline = time.monotonic() + 240
        result = server / "probe.result"
        while not result.exists() or not result.stat().st_size:
            if time.monotonic() >= deadline:
                raise TimeoutError("Missing interaction result in " + str(server))
            time.sleep(0.2)
        line = result.read_text(encoding="utf8")
        if not line.startswith(f"PASS {len(recipe['practice']['stations'])} stations,"):
            raise RuntimeError(line)
        print(line, flush=True)

    # Reopening this exact copy must never replay the construction functions.
    world_recipe.run_server(server, java, dict(recipe, functions=[], checks={}), wait, lambda *_: None)
    print("PASS server shutdown", server, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("runtime", "archive", "jar"):
        cli.add_argument(arg, type=Path)
    cli.add_argument("--work-dir", type=Path)
    run(**vars(cli.parse_args()))

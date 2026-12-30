"""Private 26.1.2 client launcher using only cached inputs and a local test identity."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
import workbench_packs

IDS = {"fabric": "26.1.2-0.20.1", "neoforge": "26.1.2-26.1.2.130"}


def allowed(rules):
    if not rules:
        return True
    result = False
    for rule in rules:
        osrule = rule.get("os", {})
        matches = (not osrule.get("name") or osrule["name"] == "windows")
        if "arch" in osrule:
            matches &= bool(re.fullmatch(osrule["arch"], "x86_64"))
        if "version" in osrule:
            import platform
            matches &= bool(re.search(osrule["version"], platform.version()))
        matches &= all(not value for value in rule.get("features", {}).values())
        if matches:
            result = rule["action"] == "allow"
    return result


def maven_path(name):
    bits = name.split(":")
    group, artifact, version = bits[:3]
    classifier = "-" + bits[3] if len(bits) > 3 else ""
    return f"{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}{classifier}.jar"


def arguments(values, variables):
    out = []
    for entry in values:
        if isinstance(entry, dict):
            if not allowed(entry.get("rules", [])):
                continue
            entry = entry["value"]
        for value in entry if isinstance(entry, list) else [entry]:
            out.append(re.sub(r"\$\{([^}]+)\}", lambda m: variables[m[1]], value))
    return out


def stage(archive, game, loader):
    with zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("manifest.json"))
        plan = workbench_packs.plan(manifest, "client")
        version = IDS[loader].split("-", 1)[1]
        if (manifest["minecraft"]["modLoaders"] != [{"id": f"{loader}-{version}", "primary": True}]
                or plan["pack"] != manifest["name"] or not manifest["name"].startswith("Personal 26.1.2 ")):
            raise ValueError("Unexpected profile")
        entries = manifest["sha512"]
        if sorted(z.namelist()) != sorted(["manifest.json", *("overrides/" + x for x in entries)]):
            raise ValueError("Unexpected archive contents")
        game.mkdir()
        for name, expected in entries.items():
            if ":" in name or Path(name).is_absolute() or ".." in Path(name).parts or Path(name).as_posix() != name:
                raise ValueError(f"Unsafe archive path: {name}")
            data = z.read("overrides/" + name)
            if hashlib.sha512(data).hexdigest() != expected:
                raise ValueError(f"Hash mismatch: {name}")
            dest = game / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(data)
    (game / "options.txt").write_text(
        "version:4790\nonboardAccessibility:false\nfullscreen:false\npauseOnLostFocus:false\n"
        "maxFps:30\nrenderDistance:6\nsimulationDistance:5\n", encoding="utf-8")
    (game / "config").mkdir(exist_ok=True)
    if loader == "neoforge":
        (game / "config/fml.toml").write_text("earlyWindowControl = false\n", encoding="utf-8")
    (game / "natives").mkdir()
    return plan


def runtime(meta, game, loader):
    vid = IDS[loader]
    metadata = json.loads((meta / "versions" / vid / (vid + ".json")).read_text(encoding="utf-8"))
    cp = []
    for lib in metadata["libraries"]:
        if not lib.get("include_in_classpath", True) or not allowed(lib.get("rules", [])):
            continue
        path = lib.get("downloads", {}).get("artifact", {}).get("path") or maven_path(lib["name"])
        file = meta / "libraries" / path
        if not file.is_file():
            raise FileNotFoundError(file)
        if str(file) not in cp:
            cp.append(str(file))
    client = (meta / "versions" / vid / (vid + ".jar") if loader == "fabric" else
              meta / "libraries/net/neoforged/minecraft-client-patched/26.1.2.130/minecraft-client-patched-26.1.2.130.jar")
    if not client.is_file():
        raise FileNotFoundError(client)
    # FML locates the installed production Minecraft and NeoForge jars using
    # libraryDirectory and the --fml version arguments. A Minecraft jar here
    # would make FML select development mode.
    if loader == "fabric":
        cp.append(str(client))
    natives = game / "natives"
    variables = {
        "natives_directory": str(natives), "launcher_name": "Workbench",
        "launcher_version": "1", "classpath": os.pathsep.join(cp),
        "library_directory": str(meta / "libraries"),
        "auth_player_name": "WorkbenchTest", "auth_uuid": "00000000000000000000000000000001",
        "auth_access_token": "0", "clientid": "0", "auth_xuid": "0",
        "version_name": vid, "game_directory": str(game), "assets_root": str(meta / "assets"),
        "assets_index_name": metadata["assetIndex"]["id"], "version_type": "release",
    }
    jvm = arguments(metadata["arguments"]["jvm"], variables)
    game_args = arguments(metadata["arguments"]["game"], variables)
    if loader == "neoforge":
        if (any("minecraft-client-patched" in x for x in cp)
                or not any(x.startswith("-DlibraryDirectory=") for x in jvm)
                or "--fml.neoForgeVersion" not in game_args or "26.1.2.130" not in game_args):
            raise ValueError("NeoForge requires production discovery")
    return [*jvm, metadata["mainClass"], *game_args], [str(client), *cp]


def compile_probe(meta, game, loader, cp):
    mods = game / "mods"
    for mod in ("hammer", "block_and_brush"):
        jar, = mods.glob(f"{mod}-26.1.2-{loader}-*.jar")
        cp.append(str(jar))
    if loader == "fabric":
        api, = mods.glob("fabric-api-*.jar")
        with zipfile.ZipFile(api) as z:
            for module in ("fabric-api-base", "fabric-lifecycle-events-v1"):
                entry, = [x for x in z.namelist() if x.startswith("META-INF/jars/" + module + "-")]
                dest = game / (module + ".jar")
                dest.write_bytes(z.read(entry))
                cp.append(str(dest))
    else:
        cp.append(str(meta / "libraries/net/neoforged/neoforge/26.1.2.130/neoforge-26.1.2.130-universal.jar"))
    out = game / "classes"
    out.mkdir()
    adapter = "Fabric.java" if loader == "fabric" else "Neo.java"
    args = game / "compile.args"
    files = ["-proc:none", "-classpath", os.pathsep.join(cp), "-d", out, ROOT / "ProfileProbe.java", ROOT / adapter]
    args.write_text("".join('"' + str(x).replace(chr(92), "/") + '"\n' for x in files), encoding="utf-8")
    subprocess.run([Path(os.environ["JAVA_HOME"]) / "bin/javac.exe", "@" + str(args)], check=True)
    with zipfile.ZipFile(mods / f"profileprobe-{loader}.jar", "x") as z:
        for f in out.rglob("*.class"):
            z.write(f, f.relative_to(out).as_posix())
        if loader == "fabric":
            z.writestr("fabric.mod.json", json.dumps({
                "schemaVersion": 1, "id": "profileprobe", "version": "1.0.0", "environment": "client",
                "entrypoints": {"client": ["local.profileprobe.Fabric"]}}))
        else:
            z.writestr("META-INF/neoforge.mods.toml",
                       'license="Private"\n[[mods]]\nmodId="profileprobe"\nversion="1.0.0"\ndisplayName="Profile Probe"\n')


def verify(game, loader, phase):
    log = (game / f"launch-{phase}.log").read_text(encoding="utf-8", errors="replace")
    markers = ["Minecraft playtest: all sound muted", "Minecraft playtest: mouse capture blocked, window hidden"]
    if loader == "neoforge":
        markers.extend(["Assuming we're launching production.", "NeoForge 26.1.2.130 (neoforge)", "Minecraft 26.1.2 (minecraft)"])
    else:
        markers.append("Loading Minecraft 26.1.2 with Fabric Loader 0.20.1")
    for marker in markers:
        if marker not in log:
            raise RuntimeError(f"Missing launch evidence: {marker}")
    result = (game / f"probe-{phase}.txt").read_text(encoding="utf-8")
    if result.splitlines()[0] != f"PASS profileprobe {phase}" or not (game / "saves/ProfileProbe/level.dat").is_file():
        raise RuntimeError(f"Incomplete probe: {result}")
    print(result, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("prepare", "fresh", "reopen"))
    parser.add_argument("loader", choices=IDS)
    parser.add_argument("archive", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("meta", type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    if not re.fullmatch("[0-9a-f]{32}", run.name) or run.parent.name != "profile-probes":
        raise ValueError("Use the private Workbench run directory")
    game = run / "game"
    command, cp = runtime(args.meta.resolve(), game, args.loader)
    if args.phase == "prepare":
        plan = stage(args.archive, game, args.loader)
        compile_probe(args.meta, game, args.loader, cp)
        (run / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        return
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    if (json.loads(os.environ.get("WORKBENCH_PACK_PLAN", "{}")) != plan
            or plan != workbench_packs.plan(workbench_packs.read_manifest(args.archive), "client")
            or os.environ.get("MINECRAFT_PLAYTEST_INPUT") != "hidden" or os.environ.get("ALSOFT_DRIVERS") != "null"
            or "mouse.jar=hidden" not in os.environ.get("JAVA_TOOL_OPTIONS", "")
            or not os.environ.get("_JAVA_OPTIONS", "").endswith(f"-Xmx{plan['heapsGiB']['client']}G")):
        raise RuntimeError("Missing matching Workbench reservation or hidden guard")
    if args.phase == "reopen":
        verify(game, args.loader, "fresh")
    cmd = [Path(os.environ["JAVA_HOME"]) / "bin/java.exe", "-Xms512M", "-XX:ActiveProcessorCount=4",
           "-Djava.awt.headless=true", "-Dfml.earlyprogresswindow=false", "-Dprofileprobe.phase=" + args.phase,
           "-Dprofileprobe.loader=" + args.loader, *command]
    with (game / f"launch-{args.phase}.log").open("xb") as log:
        process = subprocess.run(cmd, cwd=game, stdout=log, stderr=subprocess.STDOUT,
                                 creationflags=subprocess.CREATE_NO_WINDOW, timeout=600)
    if process.returncode:
        raise RuntimeError(f"{args.loader} {args.phase} exited 0x{process.returncode:08X}, see {log.name}")
    verify(game, args.loader, args.phase)


if __name__ == "__main__":
    main()

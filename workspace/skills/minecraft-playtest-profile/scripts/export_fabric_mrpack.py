"""Export the 26.1.2 Fabric playtest pack from the pinned Modrinth releases."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from export_mrpack import WORKSPACE, built_jar, check_flora_fauna_resources, playtest_overrides


def hammer_jar(checkout: Path, target: str, minecraft: str) -> Path:
    directory = checkout / "versions" / target / "build/libs"
    matches = sorted(directory.glob(f"hammer-fabric-*+{minecraft}.jar"))
    if len(matches) != 1:
        raise ValueError(f"Expected one Hammer Fabric jar in {directory}, found {len(matches)}")
    return matches[0]


def export(args: argparse.Namespace) -> None:
    manifest_path = Path(__file__).resolve().parents[1] / "addons-26.1.2-fabric.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    minecraft = manifest["minecraft"]
    target = f"{minecraft}-fabric"
    name = f"{minecraft} Fabric"
    core = built_jar(args.core, "florafauna", target)
    check_flora_fauna_resources(core, target)
    local_mods = {
        "florafauna": core,
        "hammer": hammer_jar(args.hammer, target, minecraft),
        "frenchies": built_jar(args.frenchies, "frenchies", "26.1-fabric"),
    }
    for mod_id, jar in local_mods.items():
        with ZipFile(jar) as archive:
            metadata = json.loads(archive.read("fabric.mod.json"))
        if metadata["id"] != mod_id:
            raise ValueError(f"Expected Fabric mod ID {mod_id} in {jar}, got {metadata['id']}")

    addons = manifest["modrinth"]
    version_ids = {addon["versionId"] for addon in addons}
    files = []
    paths = {f"mods/{jar.name}" for jar in local_mods.values()}
    for addon in addons:
        filename = addon["filename"]
        folder = addon["folder"]
        path = f"{folder}/{filename}"
        missing = set(addon["requires"]) - version_ids
        if missing:
            raise ValueError(f"{filename} requires missing versions {', '.join(sorted(missing))}")
        if folder not in {"mods", "shaderpacks"} or filename != Path(filename).name or path in paths:
            raise ValueError(f"Invalid or duplicate pack path {path}")
        paths.add(path)
        files.append({
            "path": path,
            "hashes": {"sha1": addon["sha1"], "sha512": addon["sha512"]},
            "env": {"client": "required", "server": "unsupported"},
            "downloads": [addon["url"]],
            "fileSize": addon["size"],
        })

    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": args.pack_version,
        "name": name,
        "summary": f"Local playtest mods for Minecraft {minecraft} Fabric.",
        "files": files,
        "dependencies": {"minecraft": minecraft, "fabric-loader": manifest["loaderVersion"]},
    }
    output = args.output.resolve() / f"{name}.mrpack"
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with ZipFile(temporary, mode="w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("modrinth.index.json", json.dumps(index, indent=2))
            for jar in local_mods.values():
                archive.write(jar, f"overrides/mods/{jar.name}")
            for path, data in playtest_overrides(args.workspace, minecraft, "fabric").items():
                archive.writestr(path, data)
        with ZipFile(temporary) as archive:
            bad_entry = archive.testzip()
            if bad_entry:
                raise ValueError(f"Invalid archive entry {bad_entry}")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"{output} ({len(files)} pinned downloads, {len(local_mods)} local mods)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("pack_version")
    parser.add_argument("core", type=Path)
    parser.add_argument("hammer", type=Path)
    parser.add_argument("frenchies", type=Path)
    parser.add_argument("--workspace", type=Path, default=WORKSPACE)
    export(parser.parse_args())

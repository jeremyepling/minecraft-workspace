"""Export the 26.1.2 Fabric playtest pack from the pinned Modrinth releases."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from export_mrpack import WORKSPACE, add_checkout_arguments, local_export_jars, mod_override_path, pack_filename, playtest_overrides


def export(args: argparse.Namespace) -> None:
    manifest_path = Path(__file__).resolve().parents[1] / "addons-26.1.2-fabric.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    minecraft = manifest["minecraft"]
    name = f"{minecraft} Fabric"
    local_mods = local_export_jars(args, minecraft, "fabric")

    addons = manifest["modrinth"]
    version_ids = {addon["versionId"] for addon in addons}
    files = []
    paths = {f"mods/{pack_filename(jar, minecraft, 'fabric')}" for jar in local_mods.values()}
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
            for mod, jar in local_mods.items():
                archive.write(jar, mod_override_path(jar, minecraft, "fabric", mod))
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
    # Keep existing direct calls with positional checkout paths working.
    for name in ("core_dir", "hammer_dir", "frenchies_dir"):
        parser.add_argument(name, type=Path, nargs="?", default=argparse.SUPPRESS)
    add_checkout_arguments(parser)
    parser.add_argument("--workspace", type=Path, default=WORKSPACE)
    export(parser.parse_args())

"""Export a local Modrinth pack from the pinned 26.3 playtest profile."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def built_jar(checkout: Path, mod_id: str, target: str) -> Path:
    properties = dict(
        line.split("=", 1)
        for line in (checkout / "gradle.properties").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    version = properties["mod_version"].strip()
    jar = checkout / "versions" / target / "build/libs" / f"{mod_id}-{target}-{version}.jar"
    if not jar.is_file():
        raise FileNotFoundError(f"Build the {target} jar for {mod_id} first: {jar}")
    return jar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", choices=("vulkan", "opengl"), default="opengl")
    parser.add_argument("--pack-version", default="1.0.0")
    parser.add_argument("--core-dir", type=Path)
    parser.add_argument("--hammer-dir", type=Path)
    parser.add_argument("--frenchies-dir", type=Path)
    parser.add_argument("--frenchies-jar", type=Path)
    args = parser.parse_args()

    script = Path(__file__).resolve()
    workspace = script.parents[3]
    root = workspace.parent
    manifest = json.loads((script.parents[1] / "addons.json").read_text(encoding="utf-8-sig"))
    target = f"{manifest['minecraft']}-{manifest['loader']}"
    cache = workspace / ".tmp/playtest-profiles" / target

    files = []
    for addon in manifest["modrinth"]:
        filename = addon["filename"]
        jar = (cache / "downloads" / filename).read_bytes()
        sha512 = hashlib.sha512(jar).hexdigest()
        if sha512.lower() != addon["sha512"].lower():
            raise ValueError(f"Checksum mismatch for {filename}")
        folder = addon["folder"]
        if addon.get("disabledReason") or (addon["project"] == "iris" and args.renderer == "vulkan"):
            folder = ".playtest-disabled-mods"
        files.append({
            "path": f"{folder}/{filename}",
            "hashes": {"sha1": hashlib.sha1(jar).hexdigest(), "sha512": sha512},
            "env": {"client": "required", "server": "unsupported"},
            "downloads": [addon["url"]],
            "fileSize": len(jar),
        })

    local = manifest["local"]
    wands = workspace / local["path"]
    if hashlib.sha256(wands.read_bytes()).hexdigest().lower() != local["sha256"].lower():
        raise ValueError("The Building Wands jar does not match the pinned checksum")
    local_jars = [
        built_jar(args.core_dir or root / "florafauna/main", "florafauna", target),
        built_jar(args.hammer_dir or root / "hammer/main", "hammer", target),
        args.frenchies_jar or built_jar(args.frenchies_dir or root / "frenchies/main", "frenchies", target),
        wands,
    ]

    settings = cache / "settings"
    options = (settings / "options.txt").read_text(encoding="utf-8-sig").splitlines()
    options = [line for line in options if not line.startswith("preferredGraphicsBackend:")]
    options.append(f"preferredGraphicsBackend:{json.dumps(args.renderer)}")
    title = f"Frenchies Playtest 26.3 ({'Vulkan' if args.renderer == 'vulkan' else 'OpenGL'})"
    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": args.pack_version,
        "name": title,
        "summary": "Frenchies and Hammer Creative playtest with pinned client mods and saved settings",
        "files": files,
        "dependencies": {"minecraft": manifest["minecraft"], manifest["loader"]: manifest["loaderVersion"]},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", ZIP_DEFLATED) as pack:
        pack.writestr("modrinth.index.json", json.dumps(index, indent=2) + "\n")
        for jar in local_jars:
            pack.write(jar, f"overrides/mods/{jar.name}")
        for config in sorted(settings.rglob("*")):
            if config.is_file() and config.name != "options.txt":
                pack.write(config, f"client-overrides/{config.relative_to(settings).as_posix()}")
        pack.writestr("client-overrides/options.txt", "\n".join(options) + "\n")
        if not (settings / "config/iris.properties").is_file():
            shader = next(addon["filename"] for addon in manifest["modrinth"]
                          if addon["project"] == "complementary-reimagined")
            pack.writestr("client-overrides/config/iris.properties",
                          f"enableShaders=true\nshaderPack={shader}\n")

    with ZipFile(args.output) as pack:
        bad_entry = pack.testzip()
        if bad_entry:
            raise ValueError(f"Invalid archive entry {bad_entry}")
    print(f"{args.output.resolve()} ({len(files)} pinned downloads, {len(local_jars)} local mods)")


if __name__ == "__main__":
    main()

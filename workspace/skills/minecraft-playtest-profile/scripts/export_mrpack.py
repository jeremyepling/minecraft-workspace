"""Export a local Modrinth pack from a pinned playtest profile."""

import argparse
from contextlib import nullcontext
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


WORKSPACE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(WORKSPACE))
from tools.playtest.sync_jar import profile_lock, read_mod_ids


def gradle_properties(checkout: Path) -> dict[str, str]:
    return dict(
        line.split("=", 1)
        for line in (checkout / "gradle.properties").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )


def built_jar(checkout: Path, mod_id: str, target: str) -> Path:
    directory = checkout / "versions" / target / "build/libs"
    version = gradle_properties(checkout).get("mod_version")
    if version is None and mod_id == "hammer" and target == "26.1.2-neoforge":
        # Hammer's 26.1 branch defines its version and archive name in gradle/shared.gradle.
        matches = sorted(directory.glob("hammer-neoforge-*+26.1.2.jar"))
        if len(matches) != 1:
            raise ValueError(f"Expected one 26.1.2 Hammer jar in {directory}, found {len(matches)}")
        return matches[0]
    if version is None:
        raise ValueError(f"Missing mod_version in {checkout / 'gradle.properties'}")
    basename = f"{mod_id}-{target}-{version.strip()}.jar"
    jar = directory / basename
    if not jar.is_file() and mod_id == "frenchies":
        # The NeoForge project currently omits the loader from the archive basename.
        legacy = directory / basename.replace("-neoforge-", "-")
        if legacy.is_file():
            jar = legacy
    if not jar.is_file():
        raise FileNotFoundError(f"Build the {target} jar for {mod_id} first: {jar}")
    return jar


def legacy_jar(checkout: Path | None, minecraft: str) -> Path:
    if checkout is None:
        raise ValueError("Pass the historical FloraFauna checkout with --core-dir")
    properties = gradle_properties(checkout)
    if properties.get("minecraft_version") != minecraft or properties.get("mod_id") != "florafauna":
        raise ValueError(f"Expected a FloraFauna checkout targeting Minecraft {minecraft}: {checkout}")
    jar = checkout / "build/libs" / f"florafauna-{properties['mod_version'].strip()}.jar"
    if not jar.is_file():
        raise FileNotFoundError(f"Build the historical FloraFauna jar first: {jar}")
    return jar


def check_flora_fauna_resources(jar: Path, target: str) -> None:
    # These generated entries are absent from a jar built before runData.
    expected = (
        "assets/florafauna/items/driftwood_planks.json",
        "assets/florafauna/blockstates/driftwood_planks.json",
        "assets/florafauna/blockstates/storage_anchor.json",
    )
    with ZipFile(jar) as archive:
        missing = [path for path in expected if path not in archive.namelist()]
    if missing:
        raise ValueError(f"FloraFauna jar {jar} is missing generated resources ({', '.join(missing)}). "
                         f"Run :{target}:runData and then :{target}:jar before exporting.")


def pack_name(minecraft: str, renderer: str) -> str:
    return f"Frenchies Playtest {minecraft} ({'Vulkan' if renderer == 'vulkan' else 'OpenGL'})"


def export(args: argparse.Namespace, manifest: dict, output: Path, renderer: str) -> None:
    root = WORKSPACE.parent
    minecraft = manifest["minecraft"]
    loader = manifest["loader"]
    target = f"{minecraft}-{loader}"
    cache = WORKSPACE / ".tmp/playtest-profiles" / f"{minecraft}-{loader}"
    version_ids = {addon["versionId"] for addon in manifest["modrinth"]}

    files = []
    for addon in manifest["modrinth"]:
        filename = addon["filename"]
        jar = (cache / "downloads" / filename).read_bytes()
        sha512 = hashlib.sha512(jar).hexdigest()
        if sha512.lower() != addon["sha512"].lower():
            raise ValueError(f"Checksum mismatch for {filename}")
        folder = addon["folder"]
        if addon.get("disabledReason") or (addon["project"] == "iris" and
                                           (renderer == "vulkan" or not version_ids.issuperset(addon["requires"]))):
            folder = ".playtest-disabled-mods"
        files.append({
            "path": f"{folder}/{filename}",
            "hashes": {"sha1": hashlib.sha1(jar).hexdigest(), "sha512": sha512},
            "env": {"client": "required", "server": "unsupported"},
            "downloads": [addon["url"]],
            "fileSize": len(jar),
        })

    local = manifest["local"]
    wands = WORKSPACE / local["path"]
    if hashlib.sha256(wands.read_bytes()).hexdigest().lower() != local["sha256"].lower():
        raise ValueError("The Building Wands jar does not match the pinned checksum")
    if minecraft == "1.21.11":
        local_jars = [legacy_jar(args.core_dir, minecraft), wands]
    else:
        checkout = "worktrees/26.1" if minecraft == "26.1.2" else "main"
        frenchies_target = "26.1-neoforge" if minecraft == "26.1.2" else target
        core_jar = built_jar(args.core_dir or root / "florafauna" / checkout, "florafauna", target)
        check_flora_fauna_resources(core_jar, target)
        local_jars = [
            core_jar,
            built_jar(args.hammer_dir or root / "hammer" / checkout, "hammer", target),
            args.frenchies_jar or built_jar(args.frenchies_dir or root / "frenchies/main", "frenchies", frenchies_target),
            wands,
        ]

    bundled_mods = []
    for addon in manifest.get("bundledMods", []):
        jar = cache / "downloads" / addon["filename"]
        if hashlib.sha512(jar.read_bytes()).hexdigest() != addon["sha512"].lower():
            raise ValueError(f"Checksum mismatch for {jar.name}")
        bundled_mods.append(jar)
    if bundled_mods:
        with ZipFile(local_jars[2]) as frenchies:
            if "data/frenchies/recipe/exercise_wheel.json" not in frenchies.namelist():
                raise ValueError("Build Frenchies from the playtest integration checkout before exporting this profile")
        local_jars.extend(bundled_mods)

    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": args.pack_version,
        "name": pack_name(minecraft, renderer),
        "summary": ("Frenchies and Hammer Creative playtest with pinned client mods and saved settings"
                    if minecraft == "26.3" else "Frenchies and Hammer playtest with pinned client mods"),
        "files": files,
        "dependencies": {"minecraft": manifest["minecraft"], manifest["loader"]: manifest["loaderVersion"]},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as pack:
        pack.writestr("modrinth.index.json", json.dumps(index, indent=2) + "\n")
        for jar in local_jars:
            pack.write(jar, f"overrides/mods/{jar.name}")
        if minecraft == "26.3":
            settings = cache / "settings"
            flywheel_config = "config/create_flywheel-client.toml"
            needs_vulkan_fallback = renderer == "vulkan" and bool(bundled_mods)
            options = (settings / "options.txt").read_text(encoding="utf-8-sig").splitlines()
            options = [line for line in options
                       if not line.startswith(("preferredGraphicsBackend:", "startedCleanly:"))]
            options.append(f"preferredGraphicsBackend:{json.dumps(renderer)}")
            # A snapshot can retain the source client's crash marker and suppress the chosen backend.
            options.append("startedCleanly:true")
            for config in sorted(settings.rglob("*")):
                if config.is_file() and config.name != "options.txt":
                    relative = config.relative_to(settings).as_posix()
                    if not (needs_vulkan_fallback and relative == flywheel_config):
                        pack.write(config, f"client-overrides/{relative}")
            pack.writestr("client-overrides/options.txt", "\n".join(options) + "\n")
            if needs_vulkan_fallback:
                saved_config = settings / flywheel_config
                config = saved_config.read_text(encoding="utf-8-sig") if saved_config.is_file() else ""
                config = re.sub(r"(?m)^backend\s*=.*\n?", "", config)
                pack.writestr(f"client-overrides/{flywheel_config}", 'backend = "create_flywheel:off"\n' + config)
            if not (settings / "config/iris.properties").is_file():
                shader = next(addon["filename"] for addon in manifest["modrinth"]
                              if addon["project"] == "complementary-reimagined")
                pack.writestr("client-overrides/config/iris.properties",
                              f"enableShaders=true\nshaderPack={shader}\n")

    with ZipFile(output) as pack:
        bad_entry = pack.testzip()
        if bad_entry:
            raise ValueError(f"Invalid archive entry {bad_entry}")
    print(f"{output.resolve()} ({len(files)} pinned downloads, {len(local_jars)} local mods)")


def managed_files(pack_path: Path, cache: Path, minecraft: str, include_contents: bool) -> dict:
    """Read managed mods and Create's external assets, with their expected hashes."""
    files = {}
    with ZipFile(pack_path) as pack:
        index = json.loads(pack.read("modrinth.index.json"))
        if index["dependencies"].get("minecraft") != minecraft or "neoforge" not in index["dependencies"]:
            raise ValueError(f"Expected a {minecraft} NeoForge pack: {pack_path}")
        for entry in index["files"]:
            folder, _, name = entry["path"].partition("/")
            if folder not in {"mods", ".playtest-disabled-mods", "create_original"}:
                continue
            if not name or name != Path(name).name or name in {".", ".."}:
                raise ValueError(f"Invalid managed path {entry['path']} in {pack_path}")
            data = (cache / name).read_bytes() if include_contents else None
            digest = entry["hashes"]["sha512"]
            if data is not None and hashlib.sha512(data).hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {name}")
            files[folder, name] = (digest, data)
        for entry in pack.namelist():
            if entry.startswith("overrides/mods/") and entry.endswith(".jar"):
                name = Path(entry).name
                data = pack.read(entry)
                # Reconcile both names under the loader-qualified key.
                if name.startswith("frenchies-26.3-") and not name.startswith("frenchies-26.3-neoforge-"):
                    name = name.replace("frenchies-26.3-", "frenchies-26.3-neoforge-", 1)
                if ("mods", name) in files:
                    raise ValueError(f"Duplicate managed mod {name} in {pack_path}")
                # Keep the original jar bytes so a developer-build receipt can be checked against its mod ID.
                files["mods", name] = (hashlib.sha512(data).hexdigest(), data)
    return files


def jar_mod_ids(data: bytes, loader: str) -> set[str]:
    try:
        with ZipFile(BytesIO(data)) as archive:
            return read_mod_ids(archive, loader)
    except (BadZipFile, KeyError, TypeError, ValueError):
        return set()


def matching_build_receipts(profile: Path, name: str, current: bytes, current_hash: str, old_hash: str,
                            old_data: bytes | None, cache: Path, loader: str) -> list[Path]:
    if old_data is None:
        pinned_file = cache / name
        if not pinned_file.is_file():
            return []
        old_data = pinned_file.read_bytes()
        if hashlib.sha512(old_data).hexdigest() != old_hash:
            return []
    expected_ids = jar_mod_ids(old_data, loader)
    if jar_mod_ids(current, loader) != expected_ids:
        return []
    receipts = []
    for mod_id in sorted(expected_ids):
        if not re.fullmatch(r"[a-z][a-z0-9_\-]*", mod_id):
            return []
        receipt = profile / ".playtest-builds" / f"{mod_id}.sha512"
        if not receipt.is_file() or receipt.read_text(encoding="ascii", errors="replace").strip().lower() != current_hash:
            return []
        receipts.append(receipt)
    return receipts


def installed_changes(profile: Path, previous: dict, desired: dict, cache: Path, loader: str) -> dict:
    changes = {}
    for folder, name in sorted(previous.keys() | desired.keys()):
        candidates = [profile / folder / name]
        if name.startswith("frenchies-26.3-neoforge-"):
            # Modrinth uses the filename saved in the export on a fresh import.
            candidates.append(profile / folder / name.replace("frenchies-26.3-neoforge-", "frenchies-26.3-", 1))
        for path in candidates:
            if path.with_suffix(".jar.disabled").is_file():
                raise ValueError(f"Review the deliberately disabled managed mod before refreshing: {path}")
        installed = [path for path in candidates if path.is_file()]
        if len(installed) > 1:
            raise ValueError(f"Multiple installed filenames for the same managed mod: {name}")
        jar = installed[0] if installed else candidates[0]
        old_hash, old_data = previous.get((folder, name), (None, None))
        new_hash, data = desired.get((folder, name), (None, None))
        if installed:
            current = jar.read_bytes()
            current_hash = hashlib.sha512(current).hexdigest()
            if current_hash == new_hash:
                continue
            if current_hash != old_hash:
                receipts = []
                if folder == "mods" and old_hash:
                    receipts = matching_build_receipts(profile, name, current, current_hash, old_hash, old_data,
                                                       cache, loader)
                if not receipts:
                    raise ValueError(f"Installed jar differs from both pack versions: {jar}")
                changes.update(dict.fromkeys(receipts))
        if data is not None or installed:
            changes[jar] = data
    return changes


def apply_changes(changes: dict, backup: Path) -> None:
    backups = {}
    for ordinal, destination in enumerate(changes, start=1):
        if destination.is_file():
            saved = backup / destination.name
            if saved.exists():
                saved = backup / str(ordinal) / destination.name
                saved.parent.mkdir()
            shutil.copy2(destination, saved)
            backups[destination] = saved

    applied = []
    try:
        for destination, data in changes.items():
            if data is None:
                destination.unlink()
            else:
                replace_file(destination, data)
            applied.append(destination)
    except OSError:
        for destination in reversed(applied):
            if destination in backups:
                replace_file(destination, backups[destination].read_bytes())
            else:
                destination.unlink(missing_ok=True)
        raise


def refresh(args: argparse.Namespace, manifest: dict) -> None:
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    minecraft = manifest["minecraft"]
    renderers = ("opengl", "vulkan") if minecraft == "26.3" else ("opengl",)
    open_gl = output / f"{pack_name(minecraft, 'opengl')}.mrpack"
    loader = manifest["loader"]
    cache = WORKSPACE / ".tmp/playtest-profiles" / f"{minecraft}-{loader}" / "downloads"
    backup_root = WORKSPACE / ".tmp/playtest-profiles/.backup"
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="before-refresh-", dir=backup_root))
    # Stage next to each destination for atomic replacements, including a profile on another drive.
    with tempfile.TemporaryDirectory(prefix=".refresh-", dir=output) as staged:
        staged = Path(staged)
        changes = {}
        for renderer in renderers:
            filename = f"{pack_name(minecraft, renderer)}.mrpack"
            candidate = staged / filename
            export(args, manifest, candidate, renderer)
            changes[output / filename] = candidate.read_bytes()
        profile = args.installed_profile.resolve() if args.installed_profile else None
        if profile and not (profile / "mods").is_dir():
            raise ValueError("Updating a profile requires its existing mods folder")
        with profile_lock(profile) if profile else nullcontext():
            if profile:
                previous_pack = args.previous_pack or open_gl
                if not previous_pack.is_file():
                    raise ValueError("Updating a profile requires its previous OpenGL export")
                previous = managed_files(previous_pack, cache, minecraft, include_contents=False)
                desired = managed_files(staged / open_gl.name, cache, minecraft, include_contents=True)
                changes.update(installed_changes(profile, previous, desired, cache, loader))
            apply_changes(changes, backup)
    for renderer in renderers:
        print(f"Updated {output / (pack_name(minecraft, renderer) + '.mrpack')}")
    if args.installed_profile:
        print(f"Updated managed jars in {args.installed_profile}")
    print(f"Backup: {backup}")


def replace_file(destination: Path, data: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", choices=("vulkan", "opengl"), default="opengl")
    parser.add_argument("--pack-version", default="1.0.0")
    parser.add_argument("--core-dir", type=Path)
    parser.add_argument("--hammer-dir", type=Path)
    parser.add_argument("--frenchies-dir", type=Path)
    parser.add_argument("--frenchies-jar", type=Path)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--installed-profile", type=Path)
    parser.add_argument("--previous-pack", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parents[1] / "addons.json")
    args = parser.parse_args()
    if args.installed_profile and not args.refresh:
        parser.error("--installed-profile requires --refresh")
    if args.previous_pack and not args.installed_profile:
        parser.error("--previous-pack requires --installed-profile")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    if args.renderer == "vulkan" and manifest["minecraft"] != "26.3":
        parser.error("Vulkan is available for the 26.3 profile")
    if args.installed_profile and manifest["minecraft"] == "1.21.11":
        parser.error("The historical profile supports export only")
    if args.refresh:
        refresh(args, manifest)
    else:
        export(args, manifest, args.output, args.renderer)


if __name__ == "__main__":
    main()

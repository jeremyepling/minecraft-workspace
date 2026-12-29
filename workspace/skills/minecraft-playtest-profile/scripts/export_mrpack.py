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
from tools.ecosystem import registry, validate_profile, validate_standalone_jar
from tools.playtest.client_settings import client_settings
from tools.playtest.sync_jar import (BRINE_MOD_ID, CLIENT_ONLY_MODS, LEGACY_BRINE_MOD_ID, LOCAL_MODS, mod_ids,
                                    pack_filename, profile_lock, read_mod_ids, validate_brine_jar)
from tools.playtest.world_defaults import AUTOMATIC_JAR, world_defaults


def playtest_overrides(workspace: Path, minecraft: str, loader: str) -> dict[str, bytes]:
    snapshot = workspace / ".tmp/playtest-profiles/26.3-neoforge/settings"
    settings = {f"client-overrides/{name}": data
                for name, data in client_settings(snapshot, minecraft, loader).items()}
    if minecraft == "26.1.2":
        settings[f"overrides/mods/{AUTOMATIC_JAR}"] = world_defaults(minecraft, loader)
    else:
        settings["overrides/playtest/Stable Test World.zip"] = world_defaults(minecraft)
    return settings


def gradle_properties(checkout: Path) -> dict[str, str]:
    return dict(
        line.split("=", 1)
        for line in (checkout / "gradle.properties").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )


def built_jar(checkout: Path, mod_id: str, target: str) -> Path:
    directory = checkout / "versions" / target / "build/libs"
    version = gradle_properties(checkout).get("mod_version")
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


def export_projects() -> list[dict]:
    projects, _ = registry(WORKSPACE / "ecosystem.json")
    return [project for project in projects.values() if project["exports"]]


def add_checkout_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--core-dir", type=Path)
    for project in export_projects():
        if project["key"] != "florafauna":
            parser.add_argument(f"--{project['key']}-dir", type=Path)


def local_export_jars(args: argparse.Namespace, minecraft: str, loader: str) -> dict[str, Path]:
    target = f"{minecraft}-{loader}"
    jars = {}
    for project in export_projects():
        mod_id = project["modId"]
        key = "core" if project["key"] == "florafauna" else project["key"].replace("-", "_")
        checkout = getattr(args, f"{key}_dir", None) or WORKSPACE.parent / project["checkout"]
        override = getattr(args, "frenchies_jar", None) if mod_id == "frenchies" else None
        if project["kind"] == "client":
            directory = checkout / "pack-client"
            version = (directory / "version.txt").read_text(encoding="utf-8").strip()
            if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
                raise ValueError(f"Invalid brine version in {directory / 'version.txt'}")
            jar = directory / "build/libs" / f"{mod_id}-{target}-{version}.jar"
            validate_brine_jar(jar, minecraft, loader)
        else:
            jar = override or built_jar(checkout, mod_id, target)
        ids = mod_ids(jar, loader)
        if ids != {mod_id} or mod_id in jars:
            raise ValueError(f"Expected a unique {loader} mod ID {mod_id} in {jar}, got {ids}")
        if mod_id == "florafauna":
            check_flora_fauna_resources(jar, target)
        validate_standalone_jar(jar, mod_id, target)
        jars[mod_id] = jar
    return jars


def mod_override_path(jar, minecraft, loader, mod=None):
    root = "client-overrides" if mod in CLIENT_ONLY_MODS else "overrides"
    return f"{root}/mods/{pack_filename(jar, minecraft, loader)}"


def pack_name(minecraft: str) -> str:
    return f"{minecraft} NeoForge"


def export(args: argparse.Namespace, manifest: dict, output: Path) -> None:
    validate_profile(manifest)
    minecraft = manifest["minecraft"]
    loader = manifest["loader"]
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
                                           not version_ids.issuperset(addon["requires"])):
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
        builds = {"florafauna": legacy_jar(args.core_dir, minecraft)}
    else:
        builds = local_export_jars(args, minecraft, loader)

    bundled_mods = []
    for addon in manifest.get("bundledMods", []):
        jar = cache / "downloads" / addon["filename"]
        if hashlib.sha512(jar.read_bytes()).hexdigest() != addon["sha512"].lower():
            raise ValueError(f"Checksum mismatch for {jar.name}")
        bundled_mods.append(jar)
    local_jars = [*builds.values(), wands, *bundled_mods]

    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": args.pack_version,
        "name": pack_name(minecraft),
        "summary": f"Local playtest mods for Minecraft {minecraft} NeoForge.",
        "files": files,
        "dependencies": {"minecraft": manifest["minecraft"], manifest["loader"]: manifest["loaderVersion"]},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as pack:
        pack.writestr("modrinth.index.json", json.dumps(index, indent=2) + "\n")
        for mod, jar in builds.items():
            pack.write(jar, mod_override_path(jar, minecraft, loader, mod))
        for jar in (wands, *bundled_mods):
            pack.write(jar, mod_override_path(jar, minecraft, loader))
        for name, data in playtest_overrides(WORKSPACE, minecraft, loader).items():
            pack.writestr(name, data)

    with ZipFile(output) as pack:
        bad_entry = pack.testzip()
        if bad_entry:
            raise ValueError(f"Invalid archive entry {bad_entry}")
    print(f"{output.resolve()} ({len(files)} pinned downloads, {len(local_jars)} local mods)")


def managed_files(pack_path: Path, cache: Path, minecraft: str, include_contents: bool) -> dict:
    """Read managed mods with their expected hashes."""
    files = {}
    with ZipFile(pack_path) as pack:
        index = json.loads(pack.read("modrinth.index.json"))
        if index["dependencies"].get("minecraft") != minecraft or "neoforge" not in index["dependencies"]:
            raise ValueError(f"Expected a {minecraft} NeoForge pack: {pack_path}")
        for entry in index["files"]:
            folder, _, name = entry["path"].partition("/")
            if folder not in {"mods", ".playtest-disabled-mods"}:
                continue
            if not name or name != Path(name).name or name in {".", ".."}:
                raise ValueError(f"Invalid managed path {entry['path']} in {pack_path}")
            data = (cache / name).read_bytes() if include_contents else None
            digest = entry["hashes"]["sha512"]
            if data is not None and hashlib.sha512(data).hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {name}")
            files[folder, name] = (digest, data)
        for entry in pack.namelist():
            if entry.startswith(("overrides/mods/", "client-overrides/mods/")) and entry.endswith(".jar"):
                name = Path(entry).name
                data = pack.read(entry)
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
    current_ids = jar_mod_ids(current, loader)
    if ({current_mod_id(mod_id) for mod_id in current_ids}
            != {current_mod_id(mod_id) for mod_id in expected_ids}
            or len(current_ids) != len(expected_ids)):
        return []
    receipts = []
    for mod_id in sorted(current_ids):
        if not re.fullmatch(r"[a-z][a-z0-9_\-]*", mod_id):
            return []
        receipt = profile / ".playtest-builds" / f"{mod_id}.sha512"
        if not receipt.is_file() or receipt.read_text(encoding="ascii", errors="replace").strip().lower() != current_hash:
            return []
        receipts.append(receipt)
    return receipts


def current_mod_id(mod_id):
    return BRINE_MOD_ID if mod_id == LEGACY_BRINE_MOD_ID else mod_id


def reconcile_local_names(profile, previous, desired, loader):
    """Match local overrides by manifest ID before comparing hashes or scheduling writes."""
    def by_id(entries):
        names = {}
        for (folder, name), (_, data) in entries.items():
            if folder != "mods" or data is None:
                continue
            ids = jar_mod_ids(data, loader)
            if len(ids) != 1:
                continue
            mod = current_mod_id(next(iter(ids)))
            if mod not in LOCAL_MODS | {"wands"}:
                continue
            if mod in names:
                raise ValueError(f"Duplicate managed mod ID {mod}")
            names[mod] = name
        return names

    old, new = by_id(previous), by_id(desired)
    names = {**old, **new}
    installed = {}
    for path in (profile / "mods").glob("*.jar*"):
        if not path.name.endswith((".jar", ".jar.disabled")):
            continue
        ids = mod_ids(path, loader)
        for mod in {current_mod_id(item) for item in ids} & names.keys():
            if path.name.endswith(".disabled") or len(ids) != 1 or mod in installed:
                raise ValueError(f"Disabled or ambiguous managed mod {mod} in {profile}")
            installed[mod] = path
    previous = previous.copy()
    aliases = {}
    for mod, name in names.items():
        if mod in old and old[mod] != name:
            previous["mods", name] = previous.pop(("mods", old[mod]))
        if mod in installed:
            aliases["mods", name] = installed[mod]
    return previous, aliases


def installed_changes(profile: Path, previous: dict, desired: dict, cache: Path, loader: str) -> dict:
    changes = {}
    previous, aliases = reconcile_local_names(profile, previous, desired, loader)
    for folder, name in sorted(previous.keys() | desired.keys()):
        target = profile / folder / name
        jar = aliases.get((folder, name), target)
        if target.with_suffix(".jar.disabled").is_file():
            raise ValueError(f"Review the deliberately disabled managed mod before refreshing: {target}")
        if jar != target and target.exists():
            raise FileExistsError(target)
        installed = jar.is_file()
        old_hash, old_data = previous.get((folder, name), (None, None))
        new_hash, data = desired.get((folder, name), (None, None))
        if installed:
            current = jar.read_bytes()
            current_hash = hashlib.sha512(current).hexdigest()
            if current_hash == new_hash and jar == target:
                continue
            if current_hash not in (old_hash, new_hash):
                receipts = []
                if folder == "mods" and old_hash:
                    receipts = matching_build_receipts(profile, name, current, current_hash, old_hash, old_data,
                                                       cache, loader)
                if not receipts:
                    raise ValueError(f"Installed jar differs from both pack versions: {jar}")
                changes.update(dict.fromkeys(receipts))
        if installed and jar != target:
            changes[jar] = None
        if data is not None or (installed and jar == target):
            changes[target] = data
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
    pack_path = output / f"{pack_name(minecraft)}.mrpack"
    loader = manifest["loader"]
    cache = WORKSPACE / ".tmp/playtest-profiles" / f"{minecraft}-{loader}" / "downloads"
    backup_root = WORKSPACE / ".tmp/playtest-profiles/.backup"
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="before-refresh-", dir=backup_root))
    # Stage next to each destination for atomic replacements, including a profile on another drive.
    with tempfile.TemporaryDirectory(prefix=".refresh-", dir=output) as staged:
        candidate = Path(staged) / pack_path.name
        export(args, manifest, candidate)
        changes = {pack_path: candidate.read_bytes()}
        profile = args.installed_profile.resolve() if args.installed_profile else None
        if profile and not (profile / "mods").is_dir():
            raise ValueError("Updating a profile requires its existing mods folder")
        with profile_lock(profile) if profile else nullcontext():
            if profile:
                previous_pack = args.previous_pack or pack_path
                if not previous_pack.is_file():
                    raise ValueError("Updating a profile requires its previous export")
                previous = managed_files(previous_pack, cache, minecraft, include_contents=False)
                desired = managed_files(candidate, cache, minecraft, include_contents=True)
                changes.update(installed_changes(profile, previous, desired, cache, loader))
            apply_changes(changes, backup)
    print(f"Updated {pack_path}")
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
    parser.add_argument("--pack-version", default="1.0.0")
    add_checkout_arguments(parser)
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
    if args.installed_profile and manifest["minecraft"] == "1.21.11":
        parser.error("The historical profile supports export only")
    if args.refresh:
        refresh(args, manifest)
    else:
        export(args, manifest, args.output)


if __name__ == "__main__":
    main()

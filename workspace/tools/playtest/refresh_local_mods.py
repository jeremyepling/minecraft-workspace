"""Refresh workspace mod overrides in an existing local Modrinth playtest pack."""

import argparse
from copy import copy
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.playtest.sync_jar import (BRINE_IDENTITIES, BRINE_MOD_ID, CLIENT_ONLY_MODS, LEGACY_BRINE_MOD_ID, LOCAL_MODS,
                                    digest, pack_filename, read_mod_ids, targets_game, validate_brine_jar)


TARGETS = {("26.1.2", "fabric"), ("26.1.2", "neoforge"), ("26.3", "fabric")}
BRINE_EXPORT_TARGETS = TARGETS | {("26.3", "neoforge")}
LOADER_KEYS = {"fabric": "fabric-loader", "neoforge": "neoforge"}
OVERRIDE_ROOTS = {"overrides", "client-overrides", "server-overrides"}


def filename_ids(name):
    stem = Path(name).stem.casefold().replace("-", "_")
    return {mod for mod in LOCAL_MODS | {LEGACY_BRINE_MOD_ID}
            if stem == mod or stem.startswith(mod + "_")}


def local_id(jar, name, minecraft, loader):
    ids = {kind: read_mod_ids(jar, kind) for kind in LOADER_KEYS}
    local = (LOCAL_MODS | {LEGACY_BRINE_MOD_ID}) & (ids["fabric"] | ids["neoforge"])
    claimed = filename_ids(name)
    if not local and not claimed:
        return None
    if len(local) != 1 or ids[loader] != local or any(ids[kind] for kind in LOADER_KEYS if kind != loader):
        raise ValueError(f"Expected one local {loader} mod ID in {name}, found {ids}")
    mod = next(iter(local))
    if claimed and mod not in claimed:
        raise ValueError(f"Filename and mod ID disagree in {name}")
    if not targets_game(jar, mod, minecraft, loader):
        raise ValueError(f"Expected a build for Minecraft {minecraft} in {name}")
    return mod


def profile_jars(profile, staging, minecraft, loader):
    jars = {}
    mods = profile / "mods"
    if not mods.is_dir():
        raise FileNotFoundError(f"Missing installed mods directory: {mods}")
    for source in mods.glob("*.jar"):
        with ZipFile(source) as jar:
            mod = local_id(jar, source.name, minecraft, loader)
        if mod is None:
            continue
        if mod == LEGACY_BRINE_MOD_ID:
            raise ValueError(f"Update the installed brine jar in {mods} before refreshing this pack")
        if mod in jars:
            raise ValueError(f"Multiple enabled jars for {mod} in {mods}")
        staged = staging / source.name
        shutil.copyfile(source, staged)
        with ZipFile(staged) as jar:
            if local_id(jar, source.name, minecraft, loader) != mod or jar.testzip():
                raise ValueError(f"Could not confirm the copied {mod} jar from {source}")
        name = pack_filename(staged, minecraft, loader)
        if source.name != name:
            raise ValueError(f"Expected the installed build {name}, found {source.name}")
        receipt = profile / ".playtest-builds" / f"{mod}.sha512"
        if receipt.exists() and digest(staged) != receipt.read_text(encoding="ascii").strip().lower():
            raise ValueError(f"Installed {mod} jar differs from its build receipt")
        jars[mod] = staged
    if missing := LOCAL_MODS - jars.keys():
        raise ValueError(f"Missing enabled mods in {mods}: {', '.join(sorted(missing))}")
    return jars


def path_key(name):
    if "\\" in name or any(part in {"", ".", ".."} for part in name.rstrip("/").split("/")):
        raise ValueError(f"Invalid pack path: {name}")
    return name.rstrip("/").casefold()


def archive_layout(archive, minecraft, loader, jars):
    entries = {}
    for entry in archive.infolist():
        key = path_key(entry.filename)
        if key in entries:
            raise ValueError(f"Duplicate archive path: {entry.filename}")
        entries[key] = entry
    index = json.loads(archive.read("modrinth.index.json"))
    dependencies = index["dependencies"]
    loaders = set(LOADER_KEYS.values()) | {"forge", "quilt-loader"}
    if (index["game"] != "minecraft" or index["formatVersion"] != 1
            or dependencies.get("minecraft") != minecraft
            or dependencies.keys() & loaders != {LOADER_KEYS[loader]}
            or not dependencies[LOADER_KEYS[loader]]):
        raise ValueError(f"Expected a Minecraft {minecraft} {loader} Modrinth pack")

    previous = {}
    local_hashes = {digest(jar) for jar in jars.values()}
    managed = jars.keys()
    for key, entry in entries.items():
        root, _, install_path = key.partition("/")
        if entry.is_dir() or root not in OVERRIDE_ROOTS or not install_path.startswith("mods/"):
            continue
        if BRINE_MOD_ID in managed and key.endswith(".jar.disabled"):
            enabled_name = entry.filename[:-len(".disabled")]
            disabled_ids = filename_ids(enabled_name)
            if not disabled_ids & BRINE_IDENTITIES:
                try:
                    with ZipFile(BytesIO(archive.read(entry))) as jar:
                        disabled_ids = read_mod_ids(jar, loader)
                except BadZipFile:
                    pass
            if disabled_ids & BRINE_IDENTITIES:
                raise ValueError(f"Review the disabled brine override before refreshing: {entry.filename}")
            continue
        if not key.endswith(".jar"):
            continue
        data = archive.read(entry)
        with ZipFile(BytesIO(data)) as jar:
            mod = local_id(jar, entry.filename, minecraft, loader)
        if mod == LEGACY_BRINE_MOD_ID:
            mod = BRINE_MOD_ID
        if mod in managed:
            if mod in previous:
                raise ValueError(f"Multiple overrides for {mod}")
            expected_root = "client-overrides" if mod in CLIENT_ONLY_MODS else "overrides"
            if root != expected_root or install_path.count("/") != 1:
                raise ValueError(f"Unexpected override location for {mod}: {entry.filename}")
            previous[mod] = entry.filename
            local_hashes.add(hashlib.sha512(data).hexdigest())
    missing = managed - previous.keys() - CLIENT_ONLY_MODS
    if minecraft == "26.1.2":
        missing.discard("block_and_brush")  # The earlier exports predate its inclusion.
    if missing:
        raise ValueError(f"Missing existing overrides: {', '.join(sorted(missing))}")

    claimed_ids = set(managed)
    if BRINE_MOD_ID in managed:
        claimed_ids.add(LEGACY_BRINE_MOD_ID)
    for entry in index["files"]:
        key = path_key(entry["path"])
        if not key.startswith("mods/") or not key.endswith(".jar"):
            continue
        if filename_ids(key) & claimed_ids or entry["hashes"].get("sha512", "").lower() in local_hashes:
            raise ValueError(f"Local mod is managed by the pack index: {entry['path']}")

    desired = {
        mod: f"{'client-overrides' if mod in CLIENT_ONLY_MODS else 'overrides'}/mods/{jar.name}"
        for mod, jar in jars.items()
    }
    remaining = entries.keys() - {path_key(name) for name in previous.values()}
    for name in desired.values():
        filename = Path(name).name.casefold()
        if any(f"{root}/mods/{filename}" in remaining for root in OVERRIDE_ROOTS):
            raise ValueError(f"Local mod destination collides with an existing override: {name}")
    return previous, desired


def file_revision(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def refresh(pack, profile, minecraft, loader, backup_dir, brine_jar=None):
    targets = BRINE_EXPORT_TARGETS if brine_jar else TARGETS
    if (minecraft, loader) not in targets:
        raise ValueError(f"Unsupported playtest target: {minecraft} {loader}")
    if pack.suffix.lower() != ".mrpack" or not pack.is_file() or pack.is_symlink():
        raise ValueError(f"Expected an existing .mrpack file: {pack}")
    original = file_revision(pack)
    with tempfile.TemporaryDirectory(dir=pack.parent) as directory:
        staging = Path(directory)
        if brine_jar is None:
            jars = profile_jars(profile, staging, minecraft, loader)
        else:
            staged = staging / brine_jar.name
            shutil.copyfile(brine_jar, staged)
            validate_brine_jar(staged, minecraft, loader)
            jars = {BRINE_MOD_ID: staged}
        updated = staging / "updated.mrpack"
        with ZipFile(pack) as source:
            previous, desired = archive_layout(source, minecraft, loader, jars)
            if previous == desired and all(source.read(name) == jars[mod].read_bytes()
                                           for mod, name in desired.items()):
                if bad_entry := source.testzip():
                    raise ValueError(f"Invalid archive entry: {bad_entry}")
                return None
            with ZipFile(updated, "w", ZIP_DEFLATED) as archive:
                archive.comment = source.comment
                for entry in source.infolist():
                    if entry.filename not in previous.values():
                        archive.writestr(copy(entry), source.read(entry))
                for mod, name in desired.items():
                    archive.write(jars[mod], name)
        with ZipFile(updated) as archive:
            if bad_entry := archive.testzip():
                raise ValueError(f"Invalid archive entry: {bad_entry}")
            for mod, name in desired.items():
                if archive.read(name) != jars[mod].read_bytes():
                    raise ValueError(f"Archive bytes differ from the installed build: {name}")
        if original != file_revision(pack):
            raise ValueError(f"Pack changed while preparing the update: {pack}")
        backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        backup_path = None
        try:
            with pack.open("rb") as source, tempfile.NamedTemporaryFile(
                    dir=backup_dir, prefix=f"{pack.stem}-", suffix=".mrpack", delete=False) as backup:
                backup_path = Path(backup.name)
                shutil.copyfileobj(source, backup)
            if original != file_revision(pack):
                raise ValueError(f"Pack changed while backing it up: {pack}")
        except BaseException:
            if backup_path is not None:
                backup_path.unlink(missing_ok=True)
            raise
        os.replace(updated, pack)
    return backup_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", required=True, type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--profile", type=Path, help="Installed profile with verified local builds")
    source.add_argument("--brine-jar", type=Path, help="Update only the brine client override")
    parser.add_argument("--minecraft", required=True, choices=["26.1.2", "26.3"])
    parser.add_argument("--loader", required=True, choices=LOADER_KEYS)
    parser.add_argument("--backup-dir", required=True, type=Path, help="Private local directory for the backup")
    args = parser.parse_args()
    try:
        backup = refresh(**vars(args))
    except (OSError, BadZipFile, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Refreshed {args.pack}. Backup saved to {backup}" if backup else f"Already current: {args.pack}")


if __name__ == "__main__":
    main()

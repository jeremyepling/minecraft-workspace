"""Replace an enrolled mod in the installed 26.1.2 profile, preserving its filename."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import tomllib
from zipfile import ZipFile


def mod_ids(path: Path, loader: str) -> set[str]:
    with ZipFile(path) as jar:
        return read_mod_ids(jar, loader)


def read_mod_ids(jar: ZipFile, loader: str) -> set[str]:
    entry = "fabric.mod.json" if loader == "fabric" else "META-INF/neoforge.mods.toml"
    try:
        data = jar.read(entry)
    except KeyError:
        return set()
    if loader == "fabric":
        return {json.loads(data)["id"]}
    return {mod["modId"] for mod in tomllib.loads(data.decode("utf-8-sig"))["mods"]}


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha512").hexdigest()


@contextmanager
def profile_lock(profile):
    import msvcrt
    receipts = profile / ".playtest-builds"
    receipts.mkdir(exist_ok=True)
    with (receipts / "sync.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        yield


def sync(loader, source, profile):
    mods = profile / "mods"
    if not mods.is_dir():
        print(f"Playtest profile has not been installed: {profile}")
        return
    ids = mod_ids(source, loader)
    if not ids:
        raise ValueError(f"Missing {loader} mod metadata in {source}")
    if any(not re.fullmatch(r"[a-z][a-z0-9_\-]*", mod) for mod in ids):
        raise ValueError(f"Invalid mod ID in {source}")
    with profile_lock(profile):
        replace_enrolled(loader, source, profile, ids)


def replace_enrolled(loader, source, profile, ids):
    # Use the installed manifest identity so renamed/versioned archives do not accumulate.
    mods = profile / "mods"
    matches = [jar for jar in mods.glob("*.jar") if ids & mod_ids(jar, loader)]
    if not matches:
        print(f"Skipping {source.name}: {', '.join(sorted(ids))} is not enabled in {profile.name}")
        return
    if len(matches) != 1 or ids != mod_ids(matches[0], loader):
        raise ValueError(f"Ambiguous installed mod identity for {source}: {matches}")
    if "florafauna" in ids:
        with ZipFile(source) as jar:
            if "assets/florafauna/blockstates/storage_anchor.json" not in jar.namelist():
                raise ValueError(f"Run the target's datagen and rebuild {source.name} before playtesting")
    dest = matches[0]
    receipts = profile / ".playtest-builds"
    with tempfile.TemporaryDirectory(dir=receipts) as staging:
        staged = Path(staging) / "artifact"
        shutil.copyfile(source, staged)
        checksum = digest(staged)
        if digest(dest) != checksum:
            os.replace(staged, dest)
        for mod in ids:
            receipt = Path(staging) / "checksum"
            receipt.write_text(checksum, encoding="ascii")
            os.replace(receipt, receipts / (mod + ".sha512"))
    print(f"Playtest ready: {source.name} -> {dest}")


if __name__ == "__main__":
    source = Path(sys.argv[2])
    artifacts = sorted(source.glob("*.jar")) if source.is_dir() else [source]
    for artifact in artifacts:
        sync(sys.argv[1], artifact, Path(sys.argv[3]))

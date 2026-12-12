"""Replace enrolled Modrinth mods by manifest identity, preserving their filenames."""

from contextlib import contextmanager
import hashlib
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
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


def wands_release(path):
    with ZipFile(path) as jar:
        mods = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))["mods"]
    version = next(mod["version"] for mod in mods if mod["modId"] == "wands")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
        raise ValueError(f"Cannot compare Building Wands release {version!r} in {path.name}")
    return version


def keep_newer_wands(dest, source):
    current, incoming = wands_release(dest), wands_release(source)
    parts = zip_longest(map(int, current.split(".")), map(int, incoming.split(".")), fillvalue=0)
    if next((old - new for old, new in parts if old != new), 0) > 0:
        print(f"Kept newer Building Wands {current} in Create_ New World (local playtest {incoming})")
        return True
    return False


def write_receipt(receipts, mod, checksum):
    with tempfile.NamedTemporaryFile(dir=receipts, delete=False, mode="w", encoding="ascii") as file:
        file.write(checksum)
    os.replace(file.name, receipts / (mod + ".sha512"))


def finish_pending(profile, mod, loader, dest):
    receipts = profile / ".playtest-builds"
    pending = receipts / (mod + ".pending.jar")
    import msvcrt

    # Keep one waiting worker per mod. A new build can replace the pending bytes.
    with (receipts / (mod + ".worker.lock")).open("a+b") as worker:
        claimed = False
        while True:
            with profile_lock(profile):
                if not claimed:
                    worker.seek(0)
                    try:
                        msvcrt.locking(worker.fileno(), msvcrt.LK_NBLCK, 1)
                    except PermissionError:
                        return
                    claimed = True
                if not pending.exists():
                    worker.close()
                    return
                if not dest.is_file() or mod_ids(dest, loader) != {mod}:
                    raise ValueError(f"Queued destination changed: {dest}")
                if mod == "wands" and profile.name == "Create_ New World" and keep_newer_wands(dest, pending):
                    pending.unlink()
                    worker.close()
                    return
                try:
                    os.replace(pending, dest)
                except PermissionError as error:
                    if error.winerror not in (5, 32, 33):
                        raise
                else:
                    write_receipt(receipts, mod, digest(dest))
                    print(f"Playtest ready: installed queued {mod} -> {dest}", flush=True)
                    worker.close()
                    return
            time.sleep(15)


def sync(loader, source, profile, *, required_id=None):
    mods = profile / "mods"
    if not mods.is_dir():
        if required_id:
            raise FileNotFoundError(f"Missing installed mods directory: {mods}")
        print(f"Playtest profile has not been installed: {profile}")
        return
    ids = mod_ids(source, loader)
    if required_id and ids != {required_id}:
        raise ValueError(f"Expected {required_id} in {source}, found {ids}")
    if not ids:
        raise ValueError(f"Missing {loader} mod metadata in {source}")
    if any(not re.fullmatch(r"[a-z][a-z0-9_\-]*", mod) for mod in ids):
        raise ValueError(f"Invalid mod ID in {source}")
    with profile_lock(profile):
        replace_enrolled(loader, source, profile, ids, required_id=required_id)


def replace_enrolled(loader, source, profile, ids, *, required_id=None):
    # Use the installed manifest identity so renamed/versioned archives do not accumulate.
    mods = profile / "mods"
    matches = [jar for jar in mods.glob("*.jar") if ids & mod_ids(jar, loader)]
    if not matches:
        if required_id == "florafauna" and profile.name == "Create_ New World":
            if any(ids & mod_ids(jar, loader) for jar in mods.glob("*.jar.disabled")):
                raise ValueError(f"FloraFauna is disabled in {profile.name}")
            dest = mods / source.name
            if dest.exists():
                raise FileExistsError(dest)
        elif required_id:
            raise FileNotFoundError(f"No enabled {', '.join(sorted(ids))} jar in {mods}")
        else:
            print(f"Skipping {source.name}: {', '.join(sorted(ids))} is not enabled in {profile.name}")
            return
    elif len(matches) != 1 or ids != mod_ids(matches[0], loader):
        raise ValueError(f"Ambiguous installed mod identity for {source}: {matches}")
    else:
        dest = matches[0]
    if required_id == "wands" and profile.name == "Create_ New World":
        if keep_newer_wands(dest, source):
            (profile / ".playtest-builds" / "wands.pending.jar").unlink(missing_ok=True)
            return
    if "florafauna" in ids:
        with ZipFile(source) as jar:
            if "assets/florafauna/blockstates/storage_anchor.json" not in jar.namelist():
                raise ValueError(f"Run the target's datagen and rebuild {source.name} before playtesting")
    receipts = profile / ".playtest-builds"
    with tempfile.TemporaryDirectory(dir=receipts) as staging:
        staged = Path(staging) / "artifact"
        shutil.copyfile(source, staged)
        checksum = digest(staged)
        if not dest.exists() or digest(dest) != checksum:
            try:
                os.replace(staged, dest)
            except PermissionError as error:
                if not required_id or not dest.is_file() or error.winerror not in (5, 32, 33):
                    raise
                pending = receipts / (required_id + ".pending.jar")
                os.replace(staged, pending)
                with (receipts / (required_id + ".pending.log")).open("a", encoding="utf-8") as log:
                    subprocess.Popen([sys.executable, "-B", __file__, "--finish-pending", str(profile),
                                      required_id, loader, dest.name], stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
                print(f"Queued {source.name} -> {dest} (waiting for Windows to release the jar)")
                return
        for mod in ids:
            write_receipt(receipts, mod, checksum)
            (receipts / (mod + ".pending.jar")).unlink(missing_ok=True)
    print(f"Playtest ready: {source.name} -> {dest}")


if __name__ == "__main__":
    if sys.argv[1] == "--finish-pending":
        profile, mod, loader, filename = sys.argv[2:]
        finish_pending(Path(profile), mod, loader, Path(profile) / "mods" / filename)
        sys.exit(0)
    if sys.argv[1] == "--main-profiles":
        mod = sys.argv[2]
        profiles, fabric, neoforge, create = map(Path, sys.argv[3:])
        sync("fabric", fabric, profiles / "26.1.2 Fabric", required_id=mod)
        sync("neoforge", neoforge, profiles / "26.1.2 NeoForge", required_id=mod)
        sync("neoforge", create, profiles / "Create_ New World", required_id=mod)
        sys.exit(0)
    source = Path(sys.argv[2])
    artifacts = sorted(source.glob("*.jar")) if source.is_dir() else [source]
    for artifact in artifacts:
        sync(sys.argv[1], artifact, Path(sys.argv[3]))

"""Replace enrolled Modrinth mods by manifest identity, using current build filenames."""

from contextlib import contextmanager
import hashlib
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


class ProfilePending(ValueError):
    """The scheduled deployer must recheck this destination before switching hosts."""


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
    for relative in ("mods", ".playtest-builds", ".playtest-builds/sync.lock"):
        if (profile / relative).resolve() != profile.resolve() / relative:
            raise ValueError(f"Redirected {relative} at {profile}")
    receipts.mkdir(exist_ok=True)
    with (receipts / "sync.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        yield


_REGISTRY = Path(__file__).resolve().parents[2] / "ecosystem.json"
_POLICY = json.loads(_REGISTRY.read_text(encoding="utf-8"))
_PROJECTS = _POLICY["projects"]
PREVIEW = _POLICY["integrationPreview"]


PREVIEW_PATH = Path("C:/Minecraft/Modrinth/profiles") / PREVIEW["directory"]


def is_preview(profile):
    # Match the actual launcher junction and aliases, never a similarly named pack.
    return profile.resolve() == PREVIEW_PATH or profile.absolute() == PREVIEW_PATH


def guard_destination(profile):
    # No generic build, direct CLI, aliased destination or legacy pending worker may
    # install here. Only workbench_integration_preview selects and commits archives.
    if is_preview(profile) or (profile / ".workbench-instance").exists():
        raise ValueError("Use Integration Preview upkeep or the verified Feature Playtest handoff")
    if (profile / "mods").resolve() != profile.resolve() / "mods":
        raise ValueError("Redirected mods directory")


LOCAL_MODS = {p["modId"] for p in _PROJECTS if p["profiles"] and p["kind"] in {"mod", "client"}}
CLIENT_ONLY_MODS = {p["modId"] for p in _PROJECTS if p["exports"] and p.get("clientOnly")}
BRINE_MOD_ID = "brine"
LEGACY_BRINE_MOD_ID = "worldstudio_menu"
BRINE_IDENTITIES = {BRINE_MOD_ID, LEGACY_BRINE_MOD_ID}


def targets_game(jar, mod, minecraft, loader):
    """Check the built artifact's exact Minecraft dependency."""
    if loader == "fabric":
        metadata = json.loads(jar.read("fabric.mod.json"))
        return metadata.get("depends", {}).get("minecraft") == minecraft
    metadata = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
    dependencies = metadata.get("dependencies", {}).get(mod, [])
    return any(dep["modId"] == "minecraft" and dep["versionRange"] == f"[{minecraft}]"
               for dep in dependencies)


def validate_brine_jar(source, minecraft, loader):
    other = "neoforge" if loader == "fabric" else "fabric"
    with ZipFile(source) as jar:
        if (read_mod_ids(jar, loader) != {BRINE_MOD_ID} or read_mod_ids(jar, other)
                or not targets_game(jar, BRINE_MOD_ID, minecraft, loader) or jar.testzip()):
            raise ValueError(f"Expected a valid brine build for Minecraft {minecraft} {loader}: {source}")
    if source.name != pack_filename(source, minecraft, loader):
        raise ValueError(f"Unexpected brine jar filename: {source.name}")


def pack_filename(source: Path, minecraft: str, loader: str) -> str:
    """Use the actual mod version, including for legacy builds with outdated filenames."""
    with ZipFile(source) as jar:
        ids = read_mod_ids(jar, loader)
        if len(ids) != 1 or not ids <= LOCAL_MODS or minecraft == "1.21.11":
            return source.name  # Preserve upstream names, including Building Wands.
        if loader == "fabric":
            version = json.loads(jar.read("fabric.mod.json"))["version"]
        else:
            version = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))["mods"][0]["version"]
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+_-]*", version):
        raise ValueError(f"Invalid mod version in {source}")
    return f"{next(iter(ids))}-{minecraft}-{loader}-{version}.jar"


def install(staged, current, target):
    """Keep only one enabled filename, even during a version change."""
    if current == target:
        os.replace(staged, target)
        return
    if target.exists() or target.with_suffix(".jar.disabled").exists():
        raise FileExistsError(target)
    # Windows rename refuses to overwrite a collision. Roll back if replacement fails.
    current.rename(target)
    try:
        os.replace(staged, target)
    except OSError:
        target.rename(current)
        raise


def migrate_brine_jar(staged, current, target, receipts, checksum):
    """Keep the retired jar outside the loader's mods directory and restore it on failure."""
    backup = Path(tempfile.mkdtemp(prefix="backup-brine-", dir=receipts)) / current.name
    shutil.copy2(current, backup)
    install(staged, current, target)
    try:
        if digest(target) != checksum:
            raise ValueError(f"brine verification failed in {target.parent}")
        write_receipt(receipts, BRINE_MOD_ID, checksum, installed=target)
    except BaseException:
        os.replace(target, staged)
        shutil.copy2(backup, current)
        raise
    print(f"brine backup saved to {backup}")


def write_marker(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="ascii") as file:
        file.write(value)
    os.replace(file.name, path)


def repair_directory(profile):
    home = os.environ.get("LOCALAPPDATA")
    if not home:
        return None
    scope = hashlib.sha256(os.fsencode(os.path.normcase(str(profile.resolve())))).hexdigest()[:32]
    root = Path(home) / "Riverside" / "workbench-v1" / scope
    if not root.is_dir():
        return None
    if root.resolve() != root:
        raise ValueError("Redirected profile repair directory")
    return root


def riverside_profile(profile):
    # Recognize the enrollment even through a junction or after a launcher rename.
    return (repair_directory(profile) is not None or
            any(re.fullmatch(r"riverside(?: industrial company|-[0-9.]+)?", p.name, re.I)
                for p in (profile, profile.resolve())))


def guard_brine(profile, ids, promotion=None):
    if ids & BRINE_IDENTITIES and riverside_profile(profile) and not promotion:
        raise ValueError("Brine in Riverside requires verified Riverside promotion")


def repair_game(profile, loader, source, ids, minecraft):
    if not ids & LOCAL_MODS or repair_directory(profile) is None:
        return minecraft
    with ZipFile(source) as jar:
        if (loader != "neoforge" or len(ids) != 1 or "fabric.mod.json" in jar.namelist()
                or not targets_game(jar, next(iter(ids)), "1.21.1", loader)):
            raise ValueError(f"Expected a Riverside 1.21.1 NeoForge build in {source}")
    return "1.21.1"


def cache_repair_build(profile, mod, target, checksum, *, promotion=None):
    """Only the enrolled Riverside profile consumes these local build receipts.

    Called under sync.lock after installation, including deferred Windows
    installs. The normal .sha512 receipt commits the new bytes to repair.
    """
    guard_brine(profile, {mod}, promotion)
    if mod not in LOCAL_MODS:
        return
    root = repair_directory(profile)
    if root is None:
        return
    cached = root / (mod + ".jar")
    if cached.resolve() != cached or target.resolve() != profile.resolve() / "mods" / target.name:
        raise ValueError("Redirected profile repair path")
    if digest(target) != checksum or mod_ids(target, "neoforge") != {mod}:
        raise ValueError(f"Unexpected installed build for {mod}")
    if target.name != pack_filename(target, "1.21.1", "neoforge"):
        raise ValueError(f"Wrong repair filename for {mod}")
    if cached.is_file() and digest(cached) == checksum:
        return
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        stage = Path(tmp.name)
    try:
        shutil.copyfile(target, stage)
        if digest(stage) != checksum:
            raise ValueError(f"Repair copy changed for {mod}")
        os.replace(stage, cached)
    finally:
        stage.unlink(missing_ok=True)


def write_receipt(receipts, mod, checksum, *, installed=None, promotion=None):
    if installed is not None:
        cache_repair_build(receipts.parent, mod, installed, checksum, promotion=promotion)
    write_marker(receipts / (mod + ".sha512"), checksum)


def finish_pending(profile, mod, loader, dest):
    guard_brine(profile, {mod})
    if mod in BRINE_IDENTITIES:
        raise ValueError("Use verified Brine scheduled retry")
    guard_destination(profile)
    receipts = profile / ".playtest-builds"
    pending = receipts / (mod + ".pending.jar")
    import msvcrt

    # Keep one waiting worker per mod. A new build can replace the pending bytes.
    with (receipts / (mod + ".worker.lock")).open("a+b") as worker:
        claimed = False
        while True:
            with profile_lock(profile):
                guard_destination(profile)
                guard_brine(profile, {mod})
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
                # A newer request can supersede this worker. Validate its bytes and the original
                # destination under the same lock before removing any installed file.
                metadata = receipts / (mod + ".pending.json")
                request = json.loads(metadata.read_text(encoding="utf-8"))
                name = request["target"]
                if (Path(name).name != name or not name.endswith(".jar")
                        or mod_ids(pending, loader) != {mod} or digest(pending) != request["sha512"]):
                    raise ValueError(f"Invalid pending build for {mod}")
                matches = [jar for jar in (profile / "mods").glob("*.jar") if mod in mod_ids(jar, loader)]
                if (len(matches) != 1 or matches[0].name != request["source"]
                        or digest(matches[0]) != request["previous"] or mod_ids(matches[0], loader) != {mod}):
                    raise ValueError(f"Queued destination changed in {profile}")
                dest = matches[0]
                target = dest.with_name(name)
                if mod in LOCAL_MODS and repair_directory(profile) is not None:
                    game = repair_game(profile, loader, pending, {mod}, None)
                    if name != pack_filename(pending, game, loader):
                        raise ValueError(f"Invalid pending Riverside filename for {mod}")
                try:
                    install(pending, dest, target)
                except PermissionError as error:
                    if error.winerror not in (5, 32, 33):
                        raise
                else:
                    write_receipt(receipts, mod, request["sha512"], installed=target)
                    metadata.unlink(missing_ok=True)
                    (receipts / (mod + ".pending.name")).unlink(missing_ok=True)
                    print(f"Playtest ready: installed queued {mod} -> {target}", flush=True)
                    worker.close()
                    return
            time.sleep(15)


def record_preview(pin, source, mod, checksum):
    """A successful handoff proves build bytes, never gameplay or parity."""
    checkout, revision, branch = pin
    if not re.fullmatch("[a-f0-9]{40}", revision) or not (branch == "main" or branch.startswith("feature/")):
        return
    try:
        root = Path(checkout).resolve(strict=True)
        if (not source.resolve(strict=True).is_relative_to(root) or digest(source) != checksum
                or not any(p["kind"] == "mod" and p.get("modId") == mod and
                           root.is_relative_to((_REGISTRY.parent.parent / p["checkout"]).resolve().parent)
                           for p in _PROJECTS)):
            return
        status = subprocess.check_output(
            ["git", "--no-optional-locks", "status", "--porcelain=v2", "--branch", "--untracked-files=normal"],
            cwd=root, timeout=5, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).decode().splitlines()
        if (f"# branch.oid {revision}" not in status or f"# branch.head {branch}" not in status
                or any(not line.startswith("# ") for line in status)):
            return
        folder = _REGISTRY.parent / ".workbench/preview-builds" / mod
        folder.mkdir(parents=True, exist_ok=True)
        record = dict(modId=mod, target="1.21.1-neoforge", revision=revision, branch=branch, sha512=checksum)
        write_marker(folder / f"{revision}-{checksum[:16]}.json", json.dumps(record))
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Preview build receipt unavailable", file=sys.stderr)


def observe_build(pin, source, mod):
    # A Gradle receipt can explain a comparison. It never authorizes installation.
    if pin and mod in LOCAL_MODS and mod_ids(source, "neoforge") == {mod}:
        with ZipFile(source) as jar:
            if targets_game(jar, mod, "1.21.1", "neoforge"):
                record_preview(pin, source, mod, digest(source))
    print("Integration Preview uses verified archives. Use Feature Playtest for feature builds.")


def sync(loader, source, profile, *, required_id=None, allow_first_install=False, minecraft="26.1.2",
         requested=None):
    guard_destination(profile)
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
        order = None
        if requested is not None and len(ids) == 1:
            order = profile / ".playtest-builds" / (next(iter(ids)) + ".requested")
            if order.exists() and int(order.read_text("ascii")) > requested:
                print(f"Superseded {source.name} for {profile.name} by a newer request")
                return
        replace_enrolled(loader, source, profile, ids, required_id=required_id,
                         allow_first_install=allow_first_install, minecraft=minecraft)
        if order:
            write_marker(order, str(requested))


def replace_enrolled(loader, source, profile, ids, *, required_id=None, allow_first_install=False,
                     minecraft="26.1.2", scheduled_retry=False, promotion=None):
    guard_destination(profile)
    guard_brine(profile, ids, promotion)
    if promotion and (not scheduled_retry or not repair_directory(profile) or ids != {BRINE_MOD_ID}
                      or loader != "neoforge" or minecraft != "1.21.1"):
        raise ValueError("Invalid Riverside handoff")
    if profile.name == "26.3 Fabric":
        if not ids <= LOCAL_MODS:
            print(f"Skipping {source.name}: only local mods sync to {profile.name}")
            return
        minecraft = "26.3"
        with ZipFile(source) as jar:
            if loader != "fabric" or json.loads(jar.read("fabric.mod.json")).get("depends", {}).get("minecraft") != minecraft:
                raise ValueError(f"Expected a {profile.name} build in {source}")
    minecraft = repair_game(profile, loader, source, ids, minecraft)
    if ids & LOCAL_MODS:
        sys.path.insert(0, str(_REGISTRY.parent / "tools"))
        try:
            from ecosystem import validate_standalone_jar
        finally:
            sys.path.pop(0)
        for mod_id in ids & LOCAL_MODS:
            validate_standalone_jar(source, mod_id, f"{minecraft}-{loader}")
    # Use the installed manifest identity so renamed/versioned archives do not accumulate.
    mods = profile / "mods"
    accepted = ids
    if allow_first_install:
        if ids != {BRINE_MOD_ID}:
            raise ValueError("Initial profile installation is only supported for brine")
        accepted = BRINE_IDENTITIES
        if any(accepted & mod_ids(jar, loader) for jar in mods.glob("*.jar.disabled")):
            raise ValueError(f"Review the disabled brine build in {mods} before updating")
    matches = [(jar, installed_ids) for jar in mods.glob("*.jar")
               if accepted & (installed_ids := mod_ids(jar, loader))]
    dest = None
    installed_ids = set()
    if not matches and not allow_first_install:
        if required_id:
            raise FileNotFoundError(f"No enabled {', '.join(sorted(ids))} jar in {mods}")
        else:
            print(f"Skipping {source.name}: {', '.join(sorted(ids))} is not enabled in {profile.name}")
            return
    elif matches:
        dest, installed_ids = matches[0]
        legacy_match = allow_first_install and installed_ids == {LEGACY_BRINE_MOD_ID}
        if len(matches) != 1 or (installed_ids != ids and not legacy_match):
            raise ValueError(f"Ambiguous installed mod identity for {source}: {matches}")
    # Other enrolled mods keep their names.
    if ids <= LOCAL_MODS or ids == {"wands"}:
        target = mods / pack_filename(source, minecraft, loader)
    else:
        target = dest
    if "florafauna" in ids:
        with ZipFile(source) as jar:
            if "assets/florafauna/blockstates/storage_anchor.json" not in jar.namelist():
                raise ValueError(f"Run the target's datagen and rebuild {source.name} before playtesting")
    receipts = profile / ".playtest-builds"
    with tempfile.TemporaryDirectory(dir=receipts) as staging:
        staged = Path(staging) / "artifact"
        shutil.copyfile(source, staged)
        checksum = digest(staged)
        if promotion and hashlib.sha256(staged.read_bytes()).hexdigest() != promotion:
            raise ValueError("Riverside pin changed while staging")
        if dest is not None and installed_ids == {LEGACY_BRINE_MOD_ID}:
            # The normal deferred updater expects the same mod ID on both sides.
            # Leave a locked legacy file in place so deployment can retry after Minecraft closes.
            migrate_brine_jar(staged, dest, target, receipts, checksum)
            print(f"Playtest ready: {source.name} -> {target}")
            return
        if dest is None:
            if target.exists() or target.with_suffix(".jar.disabled").exists():
                raise FileExistsError(target)
            staged.rename(target)
        elif target != dest or digest(dest) != checksum:
            try:
                install(staged, dest, target)
            except PermissionError as error:
                if not required_id and len(ids) == 1 and ids <= LOCAL_MODS | {"wands"}:
                    required_id = next(iter(ids))
                if not required_id or not dest.is_file() or error.winerror not in (5, 32, 33):
                    raise
                if scheduled_retry:
                    raise ProfilePending(f"Waiting for Windows to release {dest}") from error
                pending = receipts / (required_id + ".pending.jar")
                metadata = dict(target=target.name, source=dest.name, sha512=checksum, previous=digest(dest))
                write_marker(receipts / (required_id + ".pending.json"), json.dumps(metadata))
                (receipts / (required_id + ".pending.name")).write_text(target.name, encoding="utf-8")
                os.replace(staged, pending)
                with (receipts / (required_id + ".pending.log")).open("a", encoding="utf-8") as log:
                    subprocess.Popen([sys.executable, "-B", __file__, "--finish-pending", str(profile),
                                      required_id, loader, dest.name], stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
                print(f"Queued {source.name} -> {target} (waiting for Windows to release the jar)")
                return
        for mod in ids:
            write_receipt(receipts, mod, checksum, installed=target, promotion=promotion)
            (receipts / (mod + ".pending.jar")).unlink(missing_ok=True)
            (receipts / (mod + ".pending.name")).unlink(missing_ok=True)
            (receipts / (mod + ".pending.json")).unlink(missing_ok=True)
    print(f"Playtest ready: {source.name} -> {target}")
    return checksum


def sync_main_profiles(mod, profiles, fabric, neoforge, fabric_263=None, *, neo_1211=None, requested=None, preview_pin=None):
    sync("fabric", fabric, profiles / "26.1.2 Fabric", required_id=mod, requested=requested)
    sync("neoforge", neoforge, profiles / "26.1.2 NeoForge", required_id=mod, requested=requested)
    if neo_1211 is not None:
        observe_build(preview_pin, neo_1211, mod)
    if mod in LOCAL_MODS and fabric_263 is not None:
        sync("fabric", fabric_263, profiles / "26.3 Fabric", required_id=mod, requested=requested)


def sync_brine(loader, source, profile):
    profile_name = {"fabric": "Fabric", "neoforge": "NeoForge"}[loader]
    allowed = {f"26.1.2 {profile_name}": "26.1.2"}
    if loader == "fabric":
        allowed["26.3 Fabric"] = "26.3"
    else:
        allowed["1.21.1 NeoForge"] = "1.21.1"
    if profile.name not in allowed:
        raise ValueError(f"No brine update target for {profile.name} with {loader}")
    validate_brine_jar(source, allowed[profile.name], loader)
    guard_destination(profile)
    if __package__:
        from .profile_activity import busy
    else:
        from profile_activity import busy
    with profile_lock(profile):
        if busy(profile):
            raise ProfilePending(f"Waiting for {profile.name} to close")
        replace_enrolled(loader, source, profile, {BRINE_MOD_ID}, required_id=BRINE_MOD_ID,
                         minecraft=allowed[profile.name], allow_first_install=True, scheduled_retry=True)
    dest = profile / "mods" / source.name
    if not dest.is_file() or digest(dest) != digest(source):
        raise ProfilePending("Waiting for the profile to close before activating the new host")


if __name__ == "__main__":
    requested = None
    if sys.argv[1] == "--requested":
        requested = int(sys.argv[2])
        del sys.argv[1:3]
    pin = None
    if sys.argv[1] == "--preview-pin":
        pin = sys.argv[2:5]
        del sys.argv[1:5]
    if sys.argv[1] == "--observe-preview":
        mod, source = sys.argv[2:]
        observe_build(pin, Path(source), mod)
        sys.exit(0)
    if sys.argv[1] == "--validate-brine":
        game, loader, source = sys.argv[2:]
        validate_brine_jar(Path(source), game, loader)
        sys.exit(0)
    if sys.argv[1] == "--single":
        mod, loader, source, profile = sys.argv[2:]
        sync(loader, Path(source), Path(profile), required_id=mod, requested=requested)
        sys.exit(0)
    if sys.argv[1] == "--install-brine":
        loader, source, profile = sys.argv[2:]
        try:
            sync_brine(loader, Path(source), Path(profile))
        except ProfilePending as error:
            print(error)
            sys.exit(75)
        sys.exit(0)
    if sys.argv[1] == "--finish-pending":
        profile, mod, loader, filename = sys.argv[2:]
        finish_pending(Path(profile), mod, loader, Path(profile) / "mods" / filename)
        sys.exit(0)
    if sys.argv[1] == "--main-profiles":
        neo_1211 = None
        if sys.argv[4] == "--neo1211":
            neo_1211 = Path(sys.argv[5])
            del sys.argv[4:6]
        sync_main_profiles(sys.argv[2], *map(Path, sys.argv[3:]), neo_1211=neo_1211, requested=requested, preview_pin=pin)
        sys.exit(0)
    source = Path(sys.argv[2])
    artifacts = sorted(source.glob("*.jar")) if source.is_dir() else [source]
    for artifact in artifacts:
        sync(sys.argv[1], artifact, Path(sys.argv[3]), requested=requested)

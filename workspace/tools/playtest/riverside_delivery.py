"""Install only reviewed, published gameplay pins from the private Riverside archive."""
from contextlib import closing, ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from zipfile import ZipFile

if __package__:
    from . import sync_jar as sync
else:
    import sync_jar as sync

GAME = "1.21.1"
IDS = ("hammer", "block_and_brush", "frenchies", "florafauna", "brine")
NAME = "Riverside Industrial Company"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def version(value):
    require(re.fullmatch(r"\d+\.\d+\.\d+", value), "Expected a numeric release version")
    return tuple(map(int, value.split(".")))


def checksum(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def pins(manifest):
    require(manifest["name"] == NAME and manifest["game"] == GAME and
            re.fullmatch(r"neoforge-21\.1\.\d+", manifest["loader"]), "Unexpected Riverside target")
    result = {}
    for mod in IDS:
        prefix = f"{mod}-{GAME}-neoforge-"
        entry, = [row for row in manifest["mods"] if row.get("local") and row["name"].startswith(prefix)]
        name = entry["name"]
        require(name.endswith(".jar") and re.fullmatch("[0-9a-f]{64}", entry["sha256"]), "Invalid pin")
        release = name[len(prefix):-4]
        version(release)
        result[mod] = dict(name=name, version=release, sha256=entry["sha256"])
    return result


def upgrades(before, after):
    old, new = pins(before), pins(after)
    def other(pack, local):
        names = {row["name"] for row in local.values()}
        return dict(pack, mods=[row for row in pack["mods"] if row["name"] not in names])
    require(other(before, old) == other(after, new), "A broader pack change needs separate promotion")
    changed = {}
    for mod in IDS:
        if old[mod] == new[mod]:
            continue
        require(version(old[mod]["version"]) < version(new[mod]["version"]), f"Not an upgrade for {mod}")
        changed[mod] = dict(old=old[mod], new=new[mod])
    require(changed, "No gameplay upgrades")
    return changed


def jobs(db, revision):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        for key, state, detail in con.execute(
                "SELECT id,state,detail FROM queue WHERE json_extract(detail,'$.spec.revision')=? ORDER BY rowid DESC",
                (revision,)):
            job = json.loads(detail)
            spec = job["spec"]
            if spec.get("scope") == "Full" and not spec.get("dirty"):
                yield key, state, job


def checked_jar(db, mod, revision, source, expected=None, job_id=None):
    if __package__:
        from . import riverside_receipts as receipts
    else:
        import riverside_receipts as receipts
    job = receipts.latest(receipts.history(db), mod, revision, job_id)
    proof = receipts.artifact(job, mod, revision, source.name, source)
    require(not expected or proof["sha512"] == expected, "Batch artifact changed for " + mod)
    return proof["job"]


def checked_job(db, revision, manifest):
    for key, state, job in jobs(db, revision):
        spec = job["spec"]
        if spec["mod"] == "riverside" and spec["kind"] == "project":
            require(state == "PASS" and spec["pack"]["manifestSha256"] == manifest,
                    "Riverside Full checks have not passed for this manifest")
            return key
    raise ValueError("Missing Riverside Full checks for this commit")


def extract(archive, request, folder):
    require(checksum(archive) == request["archiveSha256"], "Private pack changed since validation")
    with ZipFile(archive) as files:
        names = files.namelist()
        require(len(names) == len(set(names)), "Duplicate archive path")
        index = json.loads(files.read("modrinth.index.json"))
        require(index["name"] == NAME and index["versionId"] == request["version"] and
                index["dependencies"] == {"minecraft": GAME, "neoforge": request["loader"].split("-")[1]},
                "Unexpected private import")
        for mod, update in request["changes"].items():
            pin = update["new"]
            source = folder / pin["name"]
            source.write_bytes(files.read("overrides/mods/" + source.name))
            require(checksum(source) == pin["sha256"] and sync.mod_ids(source, "neoforge") == {mod} and
                    sync.pack_filename(source, GAME, "neoforge") == source.name, f"Wrong archive build for {mod}")
            with ZipFile(source) as jar:
                require(sync.targets_game(jar, mod, GAME, "neoforge") and
                        "fabric.mod.json" not in jar.namelist() and not jar.testzip(), f"Wrong target for {mod}")


def preflight(profile, changes, cache):
    """Only replace the precise previous bytes. Allow resuming after a completed individual swap."""
    receipts = profile / ".playtest-builds"
    mods = profile / "mods"
    require(not (profile / "install-journal.json").exists(), "Modrinth installation in progress")
    files = list(mods.iterdir())
    require(not any(p.name.lower().endswith((".disabled", ".off")) for p in files), "Review disabled mods")
    active = {}
    for path in files:
        if path.suffix.lower() == ".jar":
            require(path.resolve() == path, "Redirected jar")
            ids = sync.mod_ids(path, "neoforge")
            for mod in ids.intersection(changes):
                require(mod not in active and ids == {mod}, f"Ambiguous {mod}")
                active[mod] = path
    backups = []
    for mod, change in changes.items():
        current = active.get(mod)
        receipt = receipts / (mod + ".sha512")
        copy = cache / (mod + ".jar")
        require(current and not (receipts / (mod + ".pending.jar")).exists(), f"Missing or pending {mod}")
        require(any(current.name == pin["name"] and checksum(current) == pin["sha256"]
                    for pin in (change["old"], change["new"])), f"Unknown installed {mod}")
        require(receipt.resolve() == receipt and copy.resolve() == copy, "Redirected receipt or repair file")
        if receipt.exists() or copy.exists():
            require(receipt.is_file() and copy.is_file() and
                    receipt.read_text("ascii").strip() == sync.digest(current) == sync.digest(copy),
                    f"Repair history differs for {mod}")
        backups.extend([current, receipt, copy])
    return backups


def apply(profile, cache, changes, folder, idle):
    """Caller holds the shared lock. Keep before-images outside mods, including both repair markers."""
    originals = preflight(profile, changes, cache)
    originals.extend(profile / "mods" / entry["new"]["name"] for entry in changes.values())
    receipts = profile / ".playtest-builds"
    backup = Path(tempfile.mkdtemp(dir=receipts, prefix="backup-riverside-"))
    saved = {}
    for path in dict.fromkeys(originals):
        require(path.resolve() == path, "Redirected installation target")
        saved[path] = None
        if path.exists():
            saved[path] = Path(shutil.copy2(path, backup / path.name))
    if not idle():
        return "waiting"
    expected = {}
    try:
        for mod, entry in changes.items():
            source = folder / entry["new"]["name"]
            expected[profile / "mods" / source.name] = entry["new"]["sha256"]
            expected[cache / (mod + ".jar")] = entry["new"]["sha256"]
            expected[receipts / (mod + ".sha512")] = hashlib.sha256(sync.digest(source).encode("ascii")).hexdigest()
            sync.replace_enrolled("neoforge", source, profile, {mod}, required_id=mod,
                                  minecraft=GAME, scheduled_retry=True,
                                  **({"promotion": entry["new"]["sha256"]} if mod == "brine" else {}))
            target = profile / "mods" / source.name
            require(sync.digest(target) == sync.digest(source) == sync.digest(cache / (mod + ".jar")) ==
                    (receipts / (mod + ".sha512")).read_text("ascii").strip(), f"Failed verification for {mod}")
        preflight(profile, changes, cache)
    except Exception:
        # Restore individual files only. Never touch saves, options or another mod.
        for path, previous in reversed(saved.items()):
            if path.exists() and (path not in expected or path.resolve() != path or checksum(path) != expected[path]):
                continue  # Another writer owns these bytes.
            if previous is None:
                if path in expected:
                    path.unlink(missing_ok=True)
            elif not path.is_file() or checksum(path) != checksum(previous):
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stage:
                    tmp = Path(stage.name)
                shutil.copy2(previous, tmp)
                os.replace(tmp, path)
        raise
    return "installed"


def deliver(repo, home, request, db):
    sys.path.insert(0, str(repo / "riverside"))
    import pack
    import profile_access
    profile = pack.live_profile()
    require(str(profile) == request["profile"], "Riverside profile changed")
    def ready():
        return not (home / "Pause.txt").exists() and profile_access.idle(profile)
    if not ready():
        return "waiting"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        extract(home / f"Riverside-{request['version']}.mrpack", request, folder)
        for mod, entry in request["changes"].items():
            source = request["sources"][mod]
            checked_jar(db, mod, source["revision"], folder / entry["new"]["name"],
                        source.get("sha512"), source["job"])
        with ExitStack() as stack:
            try:
                stack.enter_context(sync.profile_lock(profile))
            except PermissionError:
                return "waiting"
            require(pack.live_profile() == profile, "Riverside profile changed")
            cache = sync.repair_directory(profile)
            require(cache, "Riverside repair is not enrolled")
            if not ready():
                return "waiting"
            try:
                return apply(profile, cache, request["changes"], folder, ready)
            except sync.ProfilePending:
                # apply has rolled back all earlier members. Keep the same approval.
                return "waiting"

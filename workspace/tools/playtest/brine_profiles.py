"""Resolve explicit profiles and verified brine installations in local launcher roots."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
import tempfile
import sys
from zipfile import BadZipFile, ZipFile

if __package__:
    from ..ecosystem import supported_games
    from .sync_jar import (BRINE_IDENTITIES, BRINE_MOD_ID, ProfilePending, digest, mod_ids, pack_filename,
                           profile_lock, replace_enrolled, riverside_profile, targets_game, validate_brine_jar)
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ecosystem import supported_games
    from sync_jar import (BRINE_IDENTITIES, BRINE_MOD_ID, ProfilePending, digest, mod_ids, pack_filename,
                          profile_lock, replace_enrolled, riverside_profile, targets_game, validate_brine_jar)

CONFIG = Path.home() / ".brine/profiles.json"
DEFAULT_KEYS = {"fabric-2612", "neoforge-2612", "fabric-263"}
DEFAULT_NAMES = {"26.1.2 Fabric", "26.1.2 NeoForge", "26.3 Fabric"}


def target(path):
    if ".." in path.parts or not path.is_absolute() or path.anchor.startswith("\\\\") or not (path / "mods").is_dir():
        raise ValueError(f"Expected an installed local profile with a mods directory: {path}")
    if (path / "mods").resolve() != path.resolve() / "mods" or (path / "install-journal.json").exists():
        raise ValueError(f"Profile updating or linked mods folder: {path}")
    info = path / "minecraftinstance.json"
    if info.is_file():
        data = json.loads(info.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not data.get("isValid") or not data.get("isEnabled"):
            raise ValueError("Invalid or disabled CurseForge profile")
        loader = data["baseModLoader"]["name"]
        if not isinstance(loader, str):
            raise ValueError("Invalid CurseForge loader")
        return data["gameVersion"], loader.split("-")[0].lower()
    if path.parent.name != "profiles" or path.name in DEFAULT_NAMES:
        raise ValueError(f"Expected an additional Modrinth or CurseForge profile: {path}")
    # Use the launcher's database, not the target of a relocated profiles junction.
    database = path.parent.parent / "app.db"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as con:
        rows = con.execute("""SELECT s.game_version, s.loader FROM instances i
            JOIN instance_content_sets s ON i.applied_content_set_id=s.id
            WHERE i.path=? AND i.install_stage='installed'""", (path.name,)).fetchall()
    if len(rows) != 1:
        raise ValueError(f"Cannot identify the installed Modrinth profile: {path}")
    return rows[0]


def profiles(paths):
    if not isinstance(paths, dict):
        raise ValueError("Expected a profile key to directory map")
    seen = set()
    results = []
    for key, value in sorted(paths.items()):
        if not re.fullmatch("[a-z0-9][a-z0-9-]{0,47}", key) or key in DEFAULT_KEYS:
            raise ValueError(f"Invalid or reserved profile key: {key}")
        path = Path(value)
        game, loader = target(path)
        if path.resolve() in seen:
            raise ValueError(f"Duplicate profile: {key}")
        seen.add(path.resolve())
        if loader not in {"fabric", "neoforge"} or game not in supported_games():
            raise ValueError(f"Unsupported target for {key}")
        results.append(dict(key=key, path=str(path), game=game, loader=loader))
    return results


WORKSPACE = Path(__file__).resolve().parents[2]


def launcher_roots():
    modrinth = os.environ.get("PLAYTEST_PROFILES_DIR")
    if not modrinth and os.environ.get("APPDATA"):
        modrinth = Path(os.environ["APPDATA"]) / "ModrinthApp/profiles"
    if modrinth:
        yield Path(modrinth)
    if os.name == "nt":
        yield Path("C:/Minecraft/CurseForge/minecraft/Instances")
        yield Path.home() / "curseforge/minecraft/Instances"


def known_builds():
    # Trust local build bytes and clean parity receipts, never a mod ID or a pack's own checksum.
    known = {}
    libs = WORKSPACE.parent / "brine/pack-client/build/libs"
    for jar in libs.glob("brine-*.jar"):
        if jar.is_file() and not jar.is_symlink():
            try:
                known[digest(jar)] = jar.name
            except OSError:
                continue
    db = WORKSPACE / ".workbench/history.sqlite3"
    if db.is_file():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='queue'").fetchone():
                return known
            for (detail,) in con.execute("""SELECT detail FROM queue WHERE state='PASS'
                    AND json_extract(detail, '$.mod')='brine'"""):
                job = json.loads(detail)
                if (job["spec"].get("dirty") is None and job["spec"]["kind"] == "parity"
                        and job["spec"].get("branch") == "main"):
                    for item in job.get("artifacts", {}).values():
                        known[item["sha512"].lower()] = item["name"]
    return known


def auto_profile(path, known):
    if (path / ".workbench-instance").exists():
        return
    # Do not follow an instance redirect, a shared mods folder or an external mailbox.
    # A launcher may relocate its entire profiles directory via a junction.
    if path.resolve() != path.parent.resolve() / path.name or path.name in DEFAULT_NAMES:
        return
    for child in ("mods", "brine", ".playtest-builds"):
        if (path / child).resolve() != path.resolve() / child:
            return
    mods = path / "mods"
    candidates = [p for p in mods.glob("*.jar") if p.name.lower().startswith("brine")]
    if len(candidates) != 1:
        return
    jar = candidates[0]
    if jar.resolve().parent != mods.resolve() or jar.is_symlink() or not jar.is_file():
        return
    checksum = digest(jar)
    if checksum not in known:
        return
    if (path.parent.name == "Instances" and not (path / "minecraftinstance.json").is_file()
            or path.parent.name == "profiles" and (path / "minecraftinstance.json").exists()):
        return
    game, loader = target(path)
    if game not in supported_games() or loader not in {"fabric", "neoforge"}:
        return
    match = re.fullmatch(rf"brine-{re.escape(game)}-{loader}-(\d+\.\d+\.\d+)\.jar", known[checksum])
    if not match or mod_ids(jar, loader) != {BRINE_MOD_ID} or pack_filename(jar, game, loader) != known[checksum]:
        return
    with ZipFile(jar) as archive:
        if not targets_game(archive, BRINE_MOD_ID, game, loader):
            return
        props = dict(line.split("=", 1) for line in archive.read("brine.properties").decode().splitlines() if "=" in line)
        if (props.get("minecraft"), props.get("loader"), props.get("version")) != (game, loader, match[1]):
            return
    # Reject a second copy even when someone has renamed its jar.
    for other in mods.iterdir():
        if other == jar or not other.name.lower().endswith((".jar", ".jar.disabled")):
            continue
        if other.name.lower().startswith(("brine-", "worldstudio_menu-")):
            return
        if other.is_symlink() or BRINE_IDENTITIES & mod_ids(other, loader):
            return
    key = hashlib.sha256(os.path.normcase(str(path.resolve())).encode()).hexdigest()[:12]
    return dict(key="auto-" + key, path=str(path), game=game, loader=loader,
                automatic=True, file=jar.name, sha512=checksum, version=match[1])


def enrolled(paths, excluded):
    entries = profiles(paths)
    seen = {Path(value).resolve() for value in paths.values()} | {Path(p) for p in excluded}
    keys = DEFAULT_KEYS | set(paths)
    known = known_builds()
    for root in launcher_roots():
        if not root.is_absolute() or root.anchor.startswith("\\\\") or not root.is_dir():
            continue
        try:
            candidates = sorted(root.iterdir())
        except OSError:
            continue
        for path in candidates:
            try:
                if not path.is_dir() or path.resolve() in seen:
                    continue
                entry = auto_profile(path, known)
                if entry and entry["key"] not in keys:
                    entries.append(entry)
                    seen.add(path.resolve())
                    keys.add(entry["key"])
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, BadZipFile, sqlite3.Error):
                # A profile mid-install must not interrupt working hosts in other games.
                continue
    for entry in entries:
        path = Path(entry["path"])
        if entry["key"] == "riverside" or riverside_profile(path):
            entry["hostOnly"] = True
    return [entry for entry in entries if not (Path(entry["path"]) / ".workbench-instance").exists()]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
        json.dump(data, f, indent=2)
    os.replace(f.name, path)


def busy(profile):
    if __package__:
        from .profile_activity import busy as is_busy
    else:
        from profile_activity import busy as is_busy
    return is_busy(profile)


def install(entry, source):
    path = Path(entry["path"])
    game, loader = entry["game"], entry["loader"]
    if entry.get("hostOnly") or entry.get("key") == "riverside" or riverside_profile(path):
        raise ValueError("Brine in Riverside requires verified Riverside promotion")
    validate_brine_jar(source, game, loader)
    with ZipFile(source) as jar:
        props = dict(line.split("=", 1) for line in jar.read("brine.properties").decode().splitlines() if "=" in line)
        if props["loader"] != loader or props["minecraft"] != game:
            raise ValueError("Wrong brine build metadata")
    if __package__:
        from .sync_jar import is_preview
    else:
        from sync_jar import is_preview
    if is_preview(path):
        # Use the same entry point as the scheduled catch-up. No generic install,
        # including the already-installed shortcut, can approve an unpinned jar.
        import workbench_integration_preview as preview
        try:
            preview.deploy_brine(path, source)
        except preview.jars.ProfilePending as exc:
            raise ProfilePending(str(exc)) from exc
        return
    automatic = entry.get("automatic", False)
    if automatic and tuple(map(int, props["version"].split("."))) < tuple(map(int, entry["version"].split("."))):
        raise ValueError("Refusing to downgrade an automatically detected brine client")
    if automatic and digest(source) == entry["sha512"]:
        if digest(path / "mods" / entry["file"]) != entry["sha512"]:
            raise ValueError("The detected brine client changed before installation")
        print(f"Playtest ready: {entry['file']} -> {path}")
        return
    if busy(path):
        raise ProfilePending(f"Waiting for {path.name} to close before installing {source.name}")
    with profile_lock(path):
        if target(path) != (game, loader):
            raise ValueError("The selected profile changed before installation")
        if automatic and digest(path / "mods" / entry["file"]) != entry["sha512"]:
            raise ValueError("The detected brine client changed before installation")
        # Recheck the running instance under the same lock as Riverside repair. Let
        # Sync-Brine revalidate enrollment on retry instead of leaving a detached
        # updater that could write to a removed, disabled or moved personal profile.
        if busy(path):
            raise ProfilePending(f"Waiting for {path.name} to close before installing {source.name}")
        replace_enrolled(loader, source, path, {BRINE_MOD_ID}, required_id=BRINE_MOD_ID,
                         allow_first_install=not automatic, minecraft=game, scheduled_retry=True)
        dest = path / "mods" / source.name
        if not dest.is_file() or digest(dest) != digest(source):
            raise ProfilePending("Waiting for the profile to close before activating the new host")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    register = commands.add_parser("register")
    register.add_argument("key")
    register.add_argument("directory", type=Path)
    commands.add_parser("remove").add_argument("key")
    update = commands.add_parser("install")
    update.add_argument("key")
    update.add_argument("jar", type=Path)
    args = parser.parse_args()
    paths = json.loads(CONFIG.read_text(encoding="utf-8-sig")) if CONFIG.exists() else {}
    blocked = CONFIG.with_name("excluded-profiles.json")
    excluded = set(json.loads(blocked.read_text(encoding="utf-8-sig"))) if blocked.exists() else set()
    if args.action == "register":
        value = str(args.directory.absolute())
        if paths.get(args.key, value) != value:
            parser.error("Remove the existing key before changing its directory")
        paths[args.key] = value
        excluded.discard(str(args.directory.resolve()))
    elif args.action == "remove":
        value = paths.pop(args.key, None)
        if not value:
            value = next((e["path"] for e in enrolled(paths, excluded) if e["key"] == args.key), None)
        if not value:
            parser.error("No such registered profile")
        excluded.add(str(Path(value).resolve()))
    entries = enrolled(paths, excluded)
    if args.action == "install":
        install(next(e for e in entries if e["key"] == args.key), args.jar)
        return
    if args.action != "list":
        write_json(blocked, sorted(excluded))
        write_json(CONFIG, paths)
    print(json.dumps(entries))


if __name__ == "__main__":
    try:
        main()
    except ProfilePending as error:
        print(error)
        sys.exit(75)

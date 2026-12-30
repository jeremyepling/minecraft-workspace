"""Explicit per-user brine enrollments. Never search for or start arbitrary installed packs."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
import tempfile
import sys
from zipfile import ZipFile

if __package__:
    from ..ecosystem import supported_games
    from .sync_jar import BRINE_MOD_ID, digest, sync, validate_brine_jar
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ecosystem import supported_games
    from sync_jar import BRINE_MOD_ID, digest, sync, validate_brine_jar

CONFIG = Path.home() / ".brine/profiles.json"
ULTIMATE = "Create Ultimate Selection 2 _ Create Aeronautics  Create Addons & Aeronautics Addons"
DEFAULT_KEYS = {"ultimate", "fabric-2612", "neoforge-2612", "fabric-263"}
DEFAULT_NAMES = {"26.1.2 Fabric", "26.1.2 NeoForge", "26.3 Fabric"}


def target(path):
    if ".." in path.parts or not path.is_absolute() or path.anchor.startswith("\\\\") or not (path / "mods").is_dir():
        raise ValueError(f"Expected an installed local profile with a mods directory: {path}")
    if (path / "mods").resolve() != path.resolve() / "mods" or (path / "install-journal.json").exists():
        raise ValueError(f"Profile updating or linked mods folder: {path}")
    info = path / "minecraftinstance.json"
    if info.is_file():
        data = json.loads(info.read_text(encoding="utf-8-sig"))
        if path.name.casefold() == ULTIMATE.casefold() or (data.get("installedModpack") or {}).get("addonID") == 1324409 or not data.get("isValid") or not data.get("isEnabled"):
            raise ValueError("Managed or disabled CurseForge profile")
        return data["gameVersion"], data["baseModLoader"]["name"].split("-")[0].lower()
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


def install(entry, source):
    path = Path(entry["path"])
    game, loader = entry["game"], entry["loader"]
    validate_brine_jar(source, game, loader)
    with ZipFile(source) as jar:
        props = dict(line.split("=", 1) for line in jar.read("brine.properties").decode().splitlines() if "=" in line)
        if props["loader"] != loader or props["minecraft"] != game:
            raise ValueError("Wrong brine build metadata")
    sync(loader, source, path, required_id=BRINE_MOD_ID, allow_first_install=True, minecraft=game)
    dest = path / "mods" / source.name
    if not dest.is_file() or digest(dest) != digest(source):
        raise ValueError("Waiting for the profile to close before activating the new host")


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
    if args.action == "register":
        value = str(args.directory.absolute())
        if paths.get(args.key, value) != value:
            parser.error("Remove the existing key before changing its directory")
        paths[args.key] = value
    elif args.action == "remove":
        del paths[args.key]
    entries = profiles(paths)
    if args.action == "install":
        install(next(e for e in entries if e["key"] == args.key), args.jar)
        return
    if args.action != "list":
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False, mode="w", encoding="utf8") as f:
            json.dump(paths, f, indent=2)
        os.replace(f.name, CONFIG)
    print(json.dumps(entries))


if __name__ == "__main__":
    main()

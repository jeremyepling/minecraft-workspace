"""Local-only Minecraft library. The hosted Workbench snapshot never imports this module."""
import argparse
import contextlib
import datetime as dt
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import workbench_world_actions as actions
import urllib.request
from urllib.parse import urlsplit
import webbrowser
import zipfile
import zlib

HOME = Path(__file__).resolve().parents[1]
PORT = 8764
LAUNCHERS = {"Modrinth": "ModrinthApp", "CurseForge": "com.overwolf.curseforge",
             "Bedrock": "Microsoft.MinecraftUWP_8wekyb3d8bbwe!Game",
             "Java": "Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"}
TEST = re.compile(r"(^|[ _-])(test|testing|playtest)([ _-]|$)|^26\.\d+(?:\.\d+)? (?:fabric|neoforge)$", re.I)


def available(path):
    # Don't hydrate cloud placeholders or follow profile/world junctions.
    try:
        st = path.lstat()
        return not (path.is_symlink() or getattr(st, "st_file_attributes", 0) & 0x441400)
    except OSError:
        return False


def children(path):
    if available(path) and path.is_dir():
        for child in sorted(path.iterdir()):
            if available(child):
                yield child


def nbt(path, bedrock=False):
    """Bound decompression and tag counts even for damaged or downloaded maps."""
    with (path.open("rb") if bedrock else gzip.open(path, "rb")) as stream:
        data = stream.read(8388609)
    if len(data) > 8388608:
        raise ValueError("Large level metadata")
    f = io.BytesIO(data[8:] if bedrock else data)
    order = "<" if bedrock else ">"
    budget = 250000

    def number(code):
        return struct.unpack(order + code, f.read(struct.calcsize(order + code)))[0]

    def string():
        return f.read(number("H")).decode("utf-8", "replace")

    def read(tag, depth):
        nonlocal budget
        budget -= 1
        if depth > 64 or budget < 0 or not 1 <= tag <= 12:
            raise ValueError("Invalid tag")
        if tag == 10:
            obj = {}
            while kind := number("B"):
                name = string()
                obj[name] = read(kind, depth + 1)
            return obj
        if tag == 8:
            return string()
        if tag <= 6:
            return number("xbhiqfd"[tag])
        kind = number("B") if tag == 9 else None
        size = number("i")
        if size < 0:
            raise ValueError("Negative array length")
        if tag == 9:
            return [read(kind, depth + 1) for _ in range(size)]
        f.seek(size * {7: 1, 11: 4, 12: 8}[tag], 1)

    tag = number("B")
    string()
    root = read(tag, 0)
    return root if bedrock else root["Data"]


def identity(path):
    return hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:24]


def metadata(path, bedrock):
    level = path / "level.dat"
    result = dict(title=path.name, saved="", played=0, modified=int(level.stat().st_mtime))
    try:
        data = nbt(level, bedrock)
        name = re.sub("§.", "", data.get("LevelName") or path.name)
        ver = (".".join(map(str, data.get("lastOpenedWithVersion", [])[:3])) if bedrock
               else data.get("Version", {}).get("Name", ""))
        stamp = int(data.get("LastPlayed", 0))
        result.update(title=name, saved=str(ver), played=stamp if bedrock else stamp // 1000)
    except (OSError, EOFError, AttributeError, KeyError, TypeError, ValueError, struct.error, zlib.error):
        result["warning"] = "Could not read level metadata"
    return result


def modrinth(db):
    if not available(db):
        return {}
    with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        return {path.casefold(): (name, game, loader, version, key if stage == "installed" else None)
                for path, name, game, loader, version, key, stage in conn.execute(
                    "select i.path,i.name,s.game_version,s.loader,s.loader_version,i.id,i.install_stage from instances i "
                    "left join instance_content_sets s on s.id=i.applied_content_set_id")}


def profile_info(path, source, db, guides):
    if source == "Modrinth":
        name, game, loader, version, _ = db.get(path.name.casefold(), (path.name, "", "", "", None))
        guide = guides.get("modrinth/" + path.name, "")
        if not guide.startswith("https://") or not urlsplit(guide).hostname:
            guide = ""
        return name, game, " ".join(filter(None, [loader, version])), "", guide
    info = path / "minecraftinstance.json"
    obj = json.loads(info.read_text(encoding="utf-8-sig")) if available(info) else {}
    pack = obj.get("installedModpack") or {}
    file = pack.get("installedFile") or {}
    guide = guides.get(str(pack.get("addonID")), "")
    if not guide.startswith("https://") or not urlsplit(guide).hostname:
        guide = ""
    release = file.get("fileName", "").removesuffix(".zip")
    return (obj.get("name") or path.name, obj.get("gameVersion"),
            (obj.get("baseModLoader") or {}).get("name"), release, guide)


class Library:
    def __init__(self, root, roaming, local, home=HOME):
        self.root, self.roaming, self.local, self.home = root, roaming, local, home
        self.store = root / "Workbench Library"
        self.prefs = home / ".workbench/library.json"
        self.dev = {}
        self.confirmation = None
        self.mutex = threading.Lock()

    def preferences(self):
        return json.loads(self.prefs.read_text(encoding="utf-8")) if self.prefs.exists() else {}

    def label(self, key, role):
        if role not in ("Play", "Test", "Archive", "Auto"):
            raise ValueError("Unknown view")
        prefs = self.preferences()
        if role == "Auto":
            prefs.pop(key, None)
        else:
            prefs[key] = role
        self.prefs.parent.mkdir(exist_ok=True)
        tmp = self.prefs.with_suffix(".tmp")
        tmp.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
        tmp.replace(self.prefs)

    def scan(self):
        prefs = self.preferences()
        rows, warnings = {}, []

        def add(path, kind, title, source, role, fixed=False, **fields):
            key = identity(path)
            item = dict(id=key, path=str(path), kind=kind, title=title, source=source,
                        role=role if fixed else prefs.get(key, role), fixed=fixed, **fields)
            rows[key] = item
            return item

        def world(path, pack, role, source, bedrock=False, fixed=False, **fields):
            if not available(path) or not available(path / "level.dat") or path.resolve() != path:
                return
            data = metadata(path, bedrock)
            icon = path / ("world_icon.jpeg" if bedrock else "icon.png")
            add(path, "World", source=source, role=role, pack=pack, fixed=fixed,
                bedrock=bedrock, icon=available(icon), **data, **fields)

        def saves(path, pack, role, source, bedrock=False, **fields):
            for folder in children(path):
                world(folder, pack, role, source, bedrock, **fields)

        def archives(folder, source, name):
            for path in children(folder):
                if path.suffix.lower() not in (".zip", ".mcworld", ".mrpack") or not path.is_file():
                    continue
                try:
                    with zipfile.ZipFile(path) as z:
                        count = sum(Path(i).name == "level.dat" for i in z.namelist())
                    if count:
                        add(path, "ZIP", path.stem, source, "Archive", True, pack=name,
                            count=count, modified=int(path.stat().st_mtime))
                except (OSError, zipfile.BadZipFile):
                    warnings.append("Could not index " + path.name)

        config = self.home / ".workbench/library-settings.json"
        settings = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
        app = self.roaming / "ModrinthApp"
        try:
            db = modrinth(app / "app.db")
        except sqlite3.Error:
            warnings.append("Modrinth metadata unavailable. Showing folder names.")
            db = {}
        curse = self.root / "CurseForge/minecraft"
        for source, base in [("Modrinth", self.root / "Modrinth/profiles"),
                             ("CurseForge", curse / "Instances")]:
            for path in children(base):
                if not path.is_dir():
                    continue
                try:
                    name, game, loader, release, guide = profile_info(path, source, db, settings.get("guides", {}))
                    jars = sum(f.suffix == ".jar" for f in children(path / "mods"))
                    item = add(path, "Profile", name, source, "Test" if TEST.search(name) else "Play",
                               game=game, loader=loader, release=release, guide=guide, mods=jars)
                    if source == "Modrinth" and actions.release(game) >= (1, 20, 0):
                        item["quick"] = bool(db.get(path.name.casefold(), (None,))[-1])
                    saves(path / "saves", name, item["role"], source, parent=item["id"],
                          game=game, loader=loader, guide=guide)
                    for sub in ("backups", "simplebackups"):
                        archives(path / sub, source, name)
                except (ValueError, OSError, AttributeError, TypeError):
                    warnings.append("Could not read profile " + path.name)

        java = self.roaming / ".minecraft"
        if available(java):
            item = add(java, "Profile", "Minecraft Java", "Java", "Play")
            saves(java / "saves", item["title"], item["role"], "Java", parent=item["id"])
            if not any(entry.get("parent") == item["id"] for entry in rows.values()):
                del rows[item["id"]]  # A shared launcher home is not an installed pack.
            archives(java / "backups", "Java", "Minecraft Java")
        for base, role in [(self.roaming / "Minecraft Bedrock", "Play"),
                           (self.root / "Bedrock-Backup/Roaming", "Archive")]:
            for account in children(base / "Users"):
                saves(account / "games/com.mojang/minecraftWorlds", "Bedrock Edition", role,
                      "Bedrock", True, fixed=role == "Archive")
        for pkg in children(self.local / "Packages"):
            if pkg.name.startswith("Microsoft.MinecraftUWP_"):
                saves(pkg / "LocalState/games/com.mojang/minecraftWorlds", "Bedrock legacy",
                      "Play", "Bedrock", True)
        saves(self.root / "Vanilla-Backup/saves", "Vanilla backup", "Archive", "Java", fixed=True)
        for key in settings.get("downloads", []):
            path = self.root.parent / "Downloads" / key
            if path.resolve().is_relative_to((self.root.parent / "Downloads").resolve()):
                world(path, "Standalone download", "Play", "Downloads")
        for base, path, source in [(curse / "Backups", "saves", "CurseForge"),
                                   (self.root / "Modrinth-Legacy/profiles", "saves", "Modrinth")]:
            for folder in children(base):
                saves(folder / path, folder.name, "Archive", source, fixed=True)
                for sub in ("backups", "simplebackups"):
                    archives(folder / sub, source, folder.name)
        archives(self.store / "Imports", "Workbench", "Local Modrinth import")
        for sub, role in [("Backups", "Archive"), ("Tests", "Test")]:
            for folder in children(self.store / sub):
                receipt = folder / "source.json"
                if not available(receipt):
                    continue
                try:
                    src = json.loads(receipt.read_text(encoding="utf-8"))
                    world(folder / "world", src["pack"], role, "Workbench", src["bedrock"],
                          fixed=True, original=src["path"], game=src.get("game"), loader=src.get("loader"))
                except (ValueError, KeyError, TypeError, OSError):
                    warnings.append("Unreadable copy record " + folder.name)
        for path, group in self.dev.items():
            world(path, group, "Test", "Development", fixed=True)
        for row in rows.values():
            row["recyclable"] = (row["kind"] in ("World", "ZIP") and row["source"] != "Development"
                                 and (row["kind"] != "ZIP" or row["count"] == 1))
            row["launch"] = not row["fixed"] and row["source"] in LAUNCHERS
            if row.get("parent"):
                parent = rows[row["parent"]]
                parent["count"] = parent.get("count", 0) + 1
                row["direct"] = bool(parent.get("quick") and row.get("saved") == parent.get("game"))
        releases = sorted((p.name for p in children(java / "versions")
                           if actions.release(p.name) >= (1, 20, 0) and available(p / (p.name + ".json"))),
                          key=actions.release, reverse=True)
        targets = [r for r in rows.values() if r.get("quick")]
        for row in rows.values():
            if row["kind"] == "World":
                row["targets"] = [p["id"] for p in targets if actions.eligible(row, p)]
                saved = actions.release(row.get("saved"))
                row["imports"] = [v for v in releases if saved and not row["bedrock"]
                                  and actions.release(v) >= saved and not any(
                                      p["id"] in row["targets"] and p["game"] == v
                                      and p["loader"] == "vanilla" for p in targets)]
        pins = json.loads((self.home / "modpack-memory.json").read_text(encoding="utf-8"))
        return dict(rows=list(rows.values()), warnings=warnings, pins=pins["profiles"],
                    indexed=bool(self.dev), overhead=pins["nativeGiBPerJvm"])

    def index_development(self):
        self.dev.clear()
        for base in [self.home / name for name in (".workbench", ".tmp", "manual-playtests", "evidence",
                                                  "builds")] + [self.home.parent / "brine/local",
                                                                *self.home.parent.glob("*/main/versions/*/run")]:
            if not available(base) or base.resolve() != base:
                continue
            for root, dirs, files in os.walk(base):
                path = Path(root)
                if "level.dat" in files:
                    self.dev[path] = str(path.parent.relative_to(self.home.parent))
                    dirs.clear()
                else:
                    dirs[:] = [d for d in dirs if d not in {"libraries", "assets", "mods", ".git", "logs",
                               "region", "node_modules", "runtime-library"} and available(path / d)]

    def action(self, req):
        with self.mutex:
            op = req["op"]
            if op == "index":
                self.index_development()
            if op == "forget":
                self.dev.clear()
            if op in ("scan", "index", "forget"):
                return self.scan()
            if op == "dashboard":
                os.startfile(self.home / ".workbench/index.html")
                return {"message": "Opened Workbench"}
            rows = {r["id"]: r for r in self.scan()["rows"]}
            row = rows[req["id"]]
            path = Path(row["path"])
            if op in ("review", "recycle") and row["recyclable"]:
                return self.recycle(row, req)
            if op == "label" and not row["fixed"]:
                self.label(row["id"], req["role"])
                return self.scan()
            if op == "folder":
                os.startfile(path if path.is_dir() else path.parent, "explore")
                return {"message": "Opened in File Explorer"}
            if op == "launcher" and row["launch"]:
                source = row["source"]
                link = {"Modrinth": "Modrinth App.lnk", "CurseForge": "CurseForge.lnk"}.get(source)
                if link:
                    shortcut = self.roaming / "Microsoft/Windows/Start Menu/Programs" / link
                    if shortcut.is_file():
                        os.startfile(shortcut)
                        return {"message": "Opened " + source + ". Choose " + (row.get("pack") or row["title"])}
                target = LAUNCHERS[source]
                subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "explorer.exe"),
                                  "shell:AppsFolder\\" + target])
                return {"message": "Requested launcher. Choose " + (row.get("pack") or row["title"])}
            if row["kind"] == "World":
                if op == "import" and req["version"] in row["imports"]:
                    return self.package(row, req["version"])
                if op == "open" and row.get("direct"):
                    with unlocked(path):
                        pass
                    self.launch(rows[row["parent"]], path)
                    return {"message": "Requested Quick Play for " + row["title"] + " in " + row["game"]}
                if op == "playcopy" and req["target"] in row["targets"]:
                    target = rows[req["target"]]
                    if req.get("version") != target["game"]:
                        raise ValueError("Profile version changed. Refresh and choose again.")
                    return self.copy(row, op, target)
                if op in ("backup", "test"):
                    return self.copy(row, op)
                if op == "compare":
                    other = rows[req["other"]]
                    if other["kind"] == "World" and other["bedrock"] == row["bedrock"] and other != row:
                        return compare(path, Path(other["path"]))
            raise ValueError("Unsupported library action")

    def package(self, row, version):
        """Stage an unmodified save for a fresh vanilla instance through Modrinth's import dialog."""
        path = Path(row["path"])
        folder = self.store / "Imports"
        if folder.resolve() != folder:
            raise ValueError("Unexpected import folder")
        folder.mkdir(parents=True, exist_ok=True)
        title = re.sub(r"[^A-Za-z0-9_-]+", "-", row["title"])[:36] or "World"
        name = f"Workbench Test {version} {title} {secrets.token_hex(4)}"
        manifest = dict(formatVersion=1, game="minecraft", name=name, versionId="1.0.0",
                        files=[], dependencies={"minecraft": version})
        target = folder / (name + ".mrpack")
        with unlocked(path), tempfile.TemporaryDirectory(dir=folder) as temp:
            archive = Path(temp) / "save.mrpack"
            entries = inventory(path)
            if shutil.disk_usage(folder).free < sum(v[0] for v in entries.values()) + 1048576:
                raise ValueError("Insufficient space to prepare import")
            with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=1) as pack:
                pack.writestr("modrinth.index.json", json.dumps(manifest))
                for rel in entries:
                    if (path / rel).resolve() != path / rel or not available(path / rel):
                        raise ValueError("Linked or changed save")
                    pack.write(path / rel, "overrides/saves/WB-" + title + "/" + rel.as_posix())
            with zipfile.ZipFile(archive) as pack:
                if pack.testzip() or entries != inventory(path):
                    raise ValueError("Invalid archive or save changed. Close the world and retry.")
            archive.rename(target)
        exe = self.local / "Modrinth App/Modrinth App.exe"
        try:
            subprocess.Popen([str(exe), str(target)], cwd=exe.parent)
            message = "Confirm import in Modrinth, then refresh Workbench and select the new Test profile."
        except OSError:
            message = "Open this local pack with Modrinth to finish importing."
        return dict(message=message + " " + str(target), archive=identity(target))

    def launch(self, profile, path):
        instance = Path(profile["path"])
        if (path.parent != instance / "saves" or path.resolve() != path
                or instance.parent != self.root / "Modrinth/profiles"):
            raise ValueError("Unexpected instance path")
        db = modrinth(self.roaming / "ModrinthApp/app.db")
        _, game, _, _, key = db[instance.name.casefold()]
        if not key or game != profile["game"]:
            raise ValueError("Refresh the Modrinth profile")
        actions.quick_play(self.local, key, path.name)

    def recycle(self, row, req):
        path = Path(row["path"])
        if not available(path) or path.resolve() != path or not path.is_absolute():
            raise ValueError("Selected item is unavailable or linked")
        target = path
        if row["kind"] == "World":
            with unlocked(path):
                entries = inventory(path)
                if any(k.name == "level.dat" and k.parent != Path(".") for k in entries):
                    raise ValueError("Nested worlds require manual review")
                stamp = tuple(sorted(entries.items()))
            if row["source"] == "Workbench":
                if path.name != "world" or set(p.name for p in path.parent.iterdir()) != {"source.json", "world"}:
                    raise ValueError("Unexpected files beside the managed copy")
                target = path.parent
        else:
            stamp = (path.stat().st_mtime_ns, path.stat().st_size)
        fingerprint = (row["id"], target.stat().st_ino, stamp)
        if req["op"] == "review":
            token = secrets.token_hex(16)
            self.confirmation = (token, time.monotonic() + 120, fingerprint)
            return dict(review=token, name=row["title"], path=str(target), role=row["role"],
                        version=row.get("saved", ""), pack=row.get("pack", ""))
        pending, self.confirmation = self.confirmation, None
        if (not pending or req.get("confirm") != pending[0] or time.monotonic() > pending[1]
                or pending[2] != fingerprint):
            raise ValueError("Review the selected save again before recycling")
        actions.recycle(target)
        return dict(message="Moved " + row["title"] + " to the Recycle Bin", **self.scan())

    def copy(self, row, op, profile=None):
        source = Path(row["path"])
        directory = self.store / ("Backups" if op == "backup" else "Tests")
        if profile:
            directory = Path(profile["path"]) / "saves"
            if directory.parent.parent != self.root / "Modrinth/profiles":
                raise ValueError("Unexpected copy destination")
        if self.root.resolve() != self.root or directory.resolve() != directory:
            raise ValueError("Copy destination must be a local directory without links")
        directory.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", row["title"])[:36]
        target = directory / (dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + stem + "-" + secrets.token_hex(4))
        with unlocked(source):
            before = inventory(source)
            if shutil.disk_usage(directory).free < sum(x[0] for x in before.values()):
                raise ValueError("Insufficient space for a full copy")
            with tempfile.TemporaryDirectory(dir=directory) as staging:
                stage = Path(staging)
                dest = stage / "world"
                dest.mkdir()
                for relative in before:
                    if not available(source / relative):
                        raise ValueError("Source changed")
                    if (source / relative).resolve() != source / relative:
                        raise ValueError("Linked path in world")
                    (dest / relative).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source / relative, dest / relative)
                if hashes(source, before) != hashes(dest, inventory(dest)) or before != inventory(source):
                    raise ValueError("Source changed or verification failed. Close Minecraft and retry.")
                if profile:
                    # Publish a unique save only after verifying every file. Never replace an existing world.
                    target = directory / ("WB-" + target.name)
                    dest.rename(target)
                    try:
                        self.label(identity(target), "Test")
                        self.launch(profile, target)
                        note = "Requested Quick Play in " + profile["title"] + ". Copy folder " + target.name
                    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
                        note = "Verified copy saved. Open it in " + profile["title"] + ". " + str(exc)
                    return dict(message=note, created=identity(target))
                (stage / "source.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
                stage.rename(target)
        return dict(message="Verified independent copy in " + str(target), created=identity(target / "world"))


@contextlib.contextmanager
def unlocked(path):
    if path.resolve() != path or not available(path):
        raise ValueError("Select a local, unlinked world")
    with contextlib.ExitStack() as stack:
        for lock in [path / "session.lock", path / "db/LOCK"]:
            if lock.exists():
                if not available(lock) or lock.resolve() != lock:
                    raise ValueError("Unexpected lock link")
                stream = stack.enter_context(lock.open("rb"))
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBRLCK, 1)
                else:
                    import fcntl
                    fcntl.lockf(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        yield


def inventory(root):
    def fail(exc):
        raise exc

    result = {}
    for base, dirs, files in os.walk(root, onerror=fail):
        for name in dirs + files:
            file = Path(base) / name
            if not available(file):
                raise ValueError("World contains a link or online-only file")
        for name in files:
            file = Path(base) / name
            rel = file.relative_to(root)
            if rel in (Path("session.lock"), Path("db/LOCK")):
                continue
            info = file.stat()
            result[rel] = (info.st_size, info.st_mtime_ns)
    if Path("level.dat") not in result:
        raise ValueError("Missing level.dat")
    return result


def hashes(root, entries):
    result = {}
    for rel in entries:
        with (root / rel).open("rb") as f:
            result[rel] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def compare(first, second):
    with unlocked(first), unlocked(second):
        a, b = inventory(first), inventory(second)
        left, right = hashes(first, a), hashes(second, b)
        if a != inventory(first) or b != inventory(second):
            raise ValueError("A save changed during comparison")
        changes = sorted(str(x) for x in left.keys() | right.keys() if left.get(x) != right.get(x))
        return dict(message=(f"{len(changes)} differing files. These saves may contain different progress."
                             if changes else "Identical file contents, excluding session locks."),
                    differences=changes[:15])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, kind="application/json", status=200):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; img-src 'self'; "
                         "script-src 'nonce-" + self.server.token + "'; style-src 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send_error(403)
        if self.path == "/":
            html = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
            return self.reply(html.replace("TOKEN_HERE", self.server.token).encode(), "text/html; charset=utf-8")
        if self.path == "/health":
            return self.reply({"library": 1})
        if self.path.startswith("/icon/") and self.headers.get("Sec-Fetch-Site") == "same-origin":
            file = self.server.icons.get(self.path[6:])
            if file and available(file) and file.resolve() == file and file.stat().st_size <= 2097152:
                return self.reply(file.read_bytes(), "image/png" if file.suffix == ".png" else "image/jpeg")
        self.send_error(404)

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("X-Workbench") != self.server.token):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("Invalid request size")
            data = self.server.library.action(json.loads(self.rfile.read(size)))
            if "rows" in data:
                self.server.icons = {r["id"]: Path(r["path"]) / ("world_icon.jpeg" if r["bedrock"] else "icon.png")
                                     for r in data["rows"] if r.get("icon")}
            self.reply(data)
        except (OSError, ValueError, KeyError, TypeError, shutil.Error, sqlite3.Error, zipfile.BadZipFile) as exc:
            self.reply({"error": "Close any open world and refresh. " + str(exc)}, status=400)


def server(library, port):
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.host = "127.0.0.1:" + str(http.server_port)
    http.token = secrets.token_hex(24)
    http.library, http.icons = library, {}
    return http


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan", action="store_true", help="Print library JSON and exit")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--index-dev", action="store_true")
    args = parser.parse_args(argv)
    library = Library(Path("C:/Minecraft"), Path(os.environ["APPDATA"]), Path(os.environ["LOCALAPPDATA"]))
    if args.index_dev:
        library.index_development()
    if args.scan:
        print(json.dumps(library.scan()))
        return
    url = f"http://127.0.0.1:{PORT}/"
    try:
        http = server(library, PORT)
    except OSError:
        with urllib.request.urlopen(url + "health", timeout=2) as response:
            if json.load(response) != {"library": 1}:
                raise
        if not args.no_open:
            webbrowser.open(url)
        return
    with http:
        if not args.no_open:
            webbrowser.open(url)
        http.serve_forever()

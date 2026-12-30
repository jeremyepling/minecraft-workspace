"""Local cleanup for verified Feature.ps1 archives. Never consume paths from a saved plan."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
import uuid

import workbench as wb
from workbench_queue import exclusive

DAY = 86400
PROJECTS = ("builders-workshop", "florafauna", "frenchies", "hammer", "minecraft-toolkit", "wands", "powah")
POINTER = ".retired-worktree-pointer"
PIN = ".workbench-keep"
TARGET = re.compile(r"\d+\.\d+(?:\.\d+)?(?:-(?:fabric|neoforge|shared))?")
PACKAGE = re.compile(r"(?:block_and_brush|builders_workshop|hammer|florafauna|frenchies)-"
                     r"\d+\.\d+(?:\.\d+)?-(?:fabric|neoforge)-\d+\.\d+\.\d+\.jar")
# These directories can contain unrelated things. Match generated filenames too.
RULES = (
    (".gradle/loom-cache", "cache", r".+\.jar(?:\.backup)?"),
    (".gradle-build-cache", "cache", r"[a-f0-9]{32}"),
    ("build/loom-cache", "cache", r".+\.jar(?:\.backup)?"),
    ("build/moddev", "cache", r".+\.jar"),
    ("build/classes", "intermediate", r".+\.class"),
    ("build/tmp", "intermediate", r"previous-compilation-data\.bin"),
    ("build/dev-mods", "intermediate", r".+\.jar"),
    ("build/libs", "package", PACKAGE.pattern),
)
DAYS = {"cache": 1, "intermediate": 1, "package": 14}
PROTECTED = {".git", PIN, "level.dat", "level.dat_old", "session.lock"}
PACK_MARKERS = {"manifest.json", "modrinth.index.json", "mods", "defaultconfigs", "kubejs", "server.properties"}
KEEP_DIRS = {"saves", "world", "worlds", "logs", "reports", "test-results", "evidence", "screenshots", "backups"}


def protected(names):
    # A staged pack can include a launcher and libraries that look like generated JARs.
    for name in names:
        key = name.casefold()
        if key in PROTECTED or key in PACK_MARKERS or key.endswith((".mrpack", ".zip")):
            return True
    return False


def longpath(path):
    # Windows may have nested Loom paths longer than MAX_PATH.
    value = str(path.absolute())
    if os.name == "nt" and not value.startswith("\\\\"):
        return Path("\\\\?\\" + value)
    return path.absolute()


def linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400


def directory(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISDIR(info.st_mode) and not linked(info)


def entries(path):
    with os.scandir(path) as stream:
        return [(e.name, e.stat(follow_symlinks=False)) for e in stream]


def worktrees(main):
    output = subprocess.check_output(["git", "-C", str(main), "worktree", "list", "--porcelain", "-z"],
                                     timeout=30, stdin=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    paths = [Path(os.fsdecode(x[9:])) for x in output.split(b"\0") if x.startswith(b"worktree ")]
    if not paths or paths[0].resolve() != main.resolve():
        raise ValueError("Unexpected primary checkout")
    return paths


def retired(folder, main, active, cutoff):
    if not directory(folder):
        return False
    if folder.lstat().st_mtime > cutoff:
        return False
    marker = folder / POINTER
    contents = {name.casefold(): info for name, info in entries(folder)}
    info = contents.get(POINTER)
    if (not info or not stat.S_ISREG(info.st_mode) or linked(info) or info.st_size > 4096
            or info.st_mtime > cutoff or protected(contents)):
        return False
    path = folder.resolve()
    if any(path == p or p.is_relative_to(path) or path.is_relative_to(p) for p in active):
        return False
    # The retired pointer is evidence only. Never open its destination.
    pointer = marker.read_text(encoding="utf-8").strip()
    value = Path(pointer.removeprefix("gitdir: "))
    return (pointer.startswith("gitdir: ") and value.parent == main / ".git/worktrees"
            and value.name not in {"", ".", ".."})


def traversable(path):
    return directory(path) and not protected(os.listdir(path))


def candidates(folder):
    yield folder
    versions = folder / "versions"
    if traversable(versions):
        for name, info in entries(versions):
            if TARGET.fullmatch(name) and stat.S_ISDIR(info.st_mode) and not linked(info):
                if traversable(versions / name):
                    yield versions / name


def walk(path, match, cutoff, recursive):
    listing = entries(path)
    if protected(name for name, _ in listing):
        return
    for name, info in listing:
        if linked(info):
            continue
        if stat.S_ISDIR(info.st_mode):
            if recursive and name.casefold() not in KEEP_DIRS:
                yield from walk(path / name, match, cutoff, True)
        elif stat.S_ISREG(info.st_mode) and info.st_mtime <= cutoff and match(name):
            yield path / name, info


def files(folder, now):
    retired_at = max(folder.lstat().st_mtime, (folder / POINTER).lstat().st_mtime)
    for base in candidates(longpath(folder)):
        for relative, category, pattern in RULES:
            if retired_at > now - DAYS[category]*DAY:
                continue
            path = base
            for part in relative.split("/"):
                path /= part
                if not traversable(path):
                    break
            else:
                for file, info in walk(path, re.compile(pattern).fullmatch, now - DAYS[category]*DAY,
                                       category != "package"):
                    yield category, file, info


def remove(file, info, root):
    if not file.is_relative_to(root) or file.parent.resolve(strict=True) != file.parent:
        raise ValueError("Outside archive")
    current = file.lstat()
    if (linked(current) or not stat.S_ISREG(current.st_mode)
            or (info.st_size, info.st_mtime_ns) != (current.st_size, current.st_mtime_ns)):
        raise ValueError("Changed after inspection")
    file.unlink()


def sweep(root, now, apply):
    report = dict(mode="apply" if apply else "preview", days=DAYS, projects=[], errors=[],
                  eligibleBytes=0, removedBytes=0, removedFiles=0)
    for mod in PROJECTS:
        project = root / mod
        main, archive = project / "main", project / "archive"
        if not (directory(project) and directory(main) and traversable(archive)):
            continue
        row = dict(project=mod, scanned=0, protected=0, eligibleBytes=0, removedBytes=0,
                   counts={k: 0 for k in DAYS}, byKind={k: 0 for k in DAYS})
        report["projects"].append(row)
        try:
            registered = worktrees(main)
            row["registered"] = len(registered)
            active = [p.resolve() for p in registered]
            folders = list(archive.iterdir())
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            report["errors"].append(f"{mod}: {exc}")
            continue
        for folder in folders:
            try:
                if not retired(folder, main, active, now - DAY):
                    row["protected"] += 1
                    continue
                row["scanned"] += 1
                boundary = longpath(folder)
                for category, file, info in files(folder, now):
                    row["counts"][category] += 1
                    row["byKind"][category] += info.st_size
                    report["eligibleBytes"] += info.st_size
                    row["eligibleBytes"] += info.st_size
                    if apply:
                        remove(file, info, boundary)
                        report["removedBytes"] += info.st_size
                        report["removedFiles"] += 1
                        row["removedBytes"] += info.st_size
            except (OSError, ValueError) as exc:
                report["errors"].append(f"{mod}/{folder.name}: {exc}")
    return report


def measure(path):
    size = 0
    newest = path.lstat().st_mtime
    for name, info in entries(path):
        if linked(info) or name == ".git":
            continue
        if stat.S_ISDIR(info.st_mode):
            count, stamp = measure(path / name)
            size += count
            newest = max(newest, stamp)
        elif stat.S_ISREG(info.st_mode):
            size += info.st_size
            newest = max(newest, info.st_mtime)
    return size, newest


def review(root, now):
    """Report bulky mixed-use folders and quiet worktrees. No cleanup consumes this inventory."""
    items, errors = [], []

    def inspect(path, idle, reason, mod=None):
        try:
            size, newest = measure(longpath(path))
            days = int((now - newest) // DAY)
            if days >= idle and size >= 512 * 1024**2:
                items.append(dict(path=path.relative_to(root).as_posix(), mod=mod, bytes=size,
                                  daysIdle=days, reason=reason))
        except OSError as exc:
            errors.append(str(exc))

    for parent in (root / "workspace/.tmp", root / "workspace/claim-gameplay"):
        if directory(parent):
            for child in parent.iterdir():
                if directory(child):
                    inspect(child, 7, "Inventory only. Keep all test pack versions and saves")
    for mod in PROJECTS:
        main, other = root / mod / "main", root / mod / "worktrees"
        if not (directory(root / mod) and directory(main) and directory(other)):
            continue
        try:
            for path in worktrees(main):
                if path.parent == other and directory(path):
                    inspect(path, 14, "Registered checkout. Check the branch and local edits", mod)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            errors.append(f"{mod}: {exc}")
    return dict(mode="review", items=sorted(items, key=lambda i: -i["bytes"]), errors=errors)


def latest(name="disk-cleanup"):
    try:
        saved = json.loads((wb.DATA / (name + ".json")).read_bytes())
        if (isinstance(saved, dict) and isinstance(saved.get("completed"), (float, int))
                and isinstance(saved.get("errors"), list)
                and isinstance(saved.get("items" if name == "disk-review" else "projects"), list)):
            return saved
    except (OSError, ValueError):
        return None


def record(name, result, start):
    result.update(stamp=wb.now(), completed=time.time(), elapsedSeconds=round(time.time()-start, 2))
    temp = wb.DATA / (name + "-" + uuid.uuid4().hex + ".tmp")
    with temp.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    temp.replace(wb.DATA / (name + ".json"))
    return result


def run(apply=False, due=False, inventory=False):
    wb.DATA.mkdir(exist_ok=True)
    with exclusive(wb.DATA / "disk-cleanup.lock") as owner:
        if not owner:
            return {"skipped": "A storage sweep is already running"}
        now = time.time()
        if due and (wb.DATA / "pause-disk-cleanup").exists():
            return {"skipped": "Automatic cleanup paused"}
        if due and now - (latest() or {}).get("completed", 0) < 7 * DAY:
            return {"skipped": "Weekly cleanup is current"}
        root = wb.HOME.resolve().parent
        if inventory:
            return record("disk-review", review(root, now), now)
        result = sweep(root, now, apply or due)
        if apply or due:
            record("disk-cleanup", result, now)
        if due:
            start = time.time()
            record("disk-review", review(root, start), start)
        return result


def runtime_library(**args):
    from workbench_runtime import run as maintain
    return maintain(**args)


def register(sub, extra):
    library = sub.add_parser("runtime-library", help="Manage reviewed standalone test server JARs")
    library.add_argument("operation", choices=("preview", "apply", "verify", "restore"))
    library.add_argument("--inventory-path", help="Reviewed local JAR inventory (.jsonl.gz)")
    library.add_argument("--sha256", help="SHA-256 of the reviewed inventory")
    library.add_argument("--folder", help="Server folder relative to workspace for private restoration")
    extra["runtime-library"] = runtime_library

    cli = sub.add_parser("disk", help="Preview retention in retired worktrees")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--review", dest="inventory", action="store_true", help="List large old scratch folders and quiet worktrees without removing files")
    group.add_argument("--apply", action="store_true", help="Delete eligible generated files in retired archives")
    group.add_argument("--due", action="store_true", help="Apply only if the weekly cleanup is due")
    extra["disk"] = run

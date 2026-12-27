"""Compact a reviewed snapshot of closed, standalone test servers. Never scan packs."""
from collections import defaultdict
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import uuid

import workbench as wb
from workbench_queue import exclusive

# The audit also contains packs, development checkouts and mods. Fail closed.
ROOTS = (".workbench/restarts/", ".workbench/benchmarks/", "claim-gameplay/runs/",
         "claim-gameplay/modern-runs/", "evidence/wands-blueprint-regressions/runtime/runs/",
         "evidence/wands-blueprints-45369b6/", "evidence/wq/runs/", "evidence/wands/",
         "evidence/shared-mod-ci-multiplayer/", "evidence/shared-mod-ci-designated-multiplayer/",
         "evidence/frenchies/waystones-compat/")
MARKERS = {".workbench-keep", "manifest.json", "modrinth.index.json", "kubejs", "overrides", ".git"}
SERVER = re.compile(r"server-[0-9.]+\.jar")
HEX = re.compile("[a-f0-9]{64}")


def location(rel):
    if not rel.startswith(ROOTS) or ":" in rel or "\\" in rel:
        return None
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts):
        return None
    if not rel.endswith(".jar"):
        return None
    if "libraries" in parts:
        i = parts.index("libraries")
        if i + 3 >= len(parts) or parts[i+1] not in {
            "at", "com", "commons-beanutils", "commons-codec", "commons-collections",
            "commons-io", "commons-logging", "cpw", "de", "io", "it", "net", "org", "trove"
        }:
            return None
    elif parts[-1] in {"server.jar", "fabric-server-launch.jar"}:
        i = len(parts)-1
    elif parts[-3] == "versions" and SERVER.fullmatch(parts[-1]) and parts[-1] == f"server-{parts[-2]}.jar":
        i = len(parts)-3
    else:
        return None
    if any(p.lower() in {"mods", "packs", "modpacks", "saves", "config", "profiles", ".tmp", "backups"}
           for p in parts[:i]):
        return None
    return "/".join(parts[:i])


def check_node(path, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or getattr(info, "st_file_attributes", 0) & (0x400 | 0x1000 | 0x400000):
        raise ValueError(f"Not a local ordinary path: {path}")
    return info


def check_path(home, path):
    path.relative_to(home)
    for parent in path.parents:
        check_node(parent, True)
        if parent == home:
            break


def digest(path):
    check_node(path)
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def streams(path):
    """Only carry reviewed Loom cache metadata. Never discard unknown NTFS streams."""
    if os.name != "nt":
        return {}
    import ctypes as c
    from ctypes import wintypes as w

    class Stream(c.Structure):
        _fields_ = [("size", c.c_longlong), ("name", w.WCHAR * 296)]

    dll = c.WinDLL("kernel32", use_last_error=True)
    first = dll.FindFirstStreamW
    first.argtypes = [w.LPCWSTR, w.DWORD, c.c_void_p, w.DWORD]
    first.restype = w.HANDLE
    dll.FindNextStreamW.argtypes = [w.HANDLE, c.c_void_p]
    dll.FindClose.argtypes = [w.HANDLE]
    info = Stream()
    result = {}
    handle = first("\\\\?\\" + os.path.abspath(path), 0, c.byref(info), 0)
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        while True:
            if info.name != "::$DATA":
                if info.name not in (":ETag:$DATA", ":LoomHash:$DATA") or info.size > 1024:
                    raise ValueError(f"Unexpected stream on {path}")
                result[info.name] = Path(str(path) + info.name).read_bytes()
            if not dll.FindNextStreamW(handle, c.byref(info)):
                if c.get_last_error() != 38:  # ERROR_HANDLE_EOF
                    raise c.WinError(c.get_last_error())
                return result
    finally:
        dll.FindClose(handle)


def object_key(content, metadata):
    if not metadata:
        return content
    return content + "-" + hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()


def identity(path):
    return object_key(digest(path), {name: hashlib.sha256(value).hexdigest()
                                    for name, value in streams(path).items()})


def inventory(blob):
    by_hash = defaultdict(list)
    seen = set()
    for line in gzip.decompress(blob).splitlines():
        row = json.loads(line)
        if row["category"] != "runtime" or row["links"] != 1 or not row["path"].startswith("workspace/"):
            continue
        rel = row["path"][len("workspace/"):]
        base = location(rel)
        if base is None:
            continue
        key = row["sha256"]
        if rel.casefold() in seen or not HEX.fullmatch(key) or row["bytes"] <= 0:
            raise ValueError(f"Invalid inventory entry: {rel}")
        seen.add(rel.casefold())
        by_hash[object_key(key, row.get("streams"))].append((rel, base, row))
    return {key: rows for key, rows in by_hash.items() if len(rows) >= 3}


def check_server(home, base):
    server = home / base
    check_path(home, server / "libraries")
    check_node(server / "libraries", True)
    for folder in (server, *server.parents):
        if folder == home:
            break
        names = {x.casefold() for x in os.listdir(folder)}
        if names & MARKERS or (folder == server and any(x.endswith((".zip", ".mrpack")) for x in names)):
            raise ValueError(f"Protected folder: {folder}")


def original(path, row, info):
    return (info.st_nlink == 1 and str(info.st_dev) == row["volume"] and str(info.st_ino) == row["fileId"]
            and info.st_size == row["bytes"] and str(info.st_mtime_ns) == row["modifiedNs"]
            and info.st_mode & stat.S_IWRITE)


def checked_copy(source, dest, key, *, private_time=None):
    tmp = dest.with_name(".copy-" + uuid.uuid4().hex)
    try:
        with source.open("rb") as inp, tmp.open("xb") as out:
            shutil.copyfileobj(inp, out, 1024**2)
            out.flush()
            os.fsync(out.fileno())
        for name, data in streams(source).items():
            Path(str(tmp) + name).write_bytes(data)
        if identity(tmp) != key:
            raise ValueError(f"Copy verification failed: {source}")
        if private_time is None:
            tmp.chmod(stat.S_IREAD)
            tmp.rename(dest)
        else:
            os.utime(tmp, ns=(private_time, private_time))
            replace_readonly(tmp, dest)
    finally:
        if tmp.exists():
            tmp.chmod(stat.S_IWRITE)
            tmp.unlink()


def replace_readonly(src, dest):
    """Replace one name without clearing the shared file's read-only attribute."""
    if os.name != "nt":
        os.replace(src, dest)
        return
    import ctypes as c
    from ctypes import wintypes as w
    dll = c.WinDLL("kernel32", use_last_error=True)
    create = dll.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    rename = dll.SetFileInformationByHandle
    rename.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
    dll.CloseHandle.argtypes = [w.HANDLE]
    class Rename(c.Structure):
        _fields_ = [("flags", w.DWORD), ("root", w.HANDLE), ("size", w.DWORD), ("name", w.WCHAR * (len(str(dest))*2+1))]
    # FileRenameInfoEx: replace, POSIX semantics and ignore read-only on destination.
    info = Rename(0x43, None, len(str(dest).encode("utf-16-le")), str(dest))
    handle = create(str(src), 0x10000, 7, None, 3, 0, None)
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        if not rename(handle, 22, c.byref(info), c.sizeof(info)):
            raise c.WinError(c.get_last_error())
    finally:
        dll.CloseHandle(handle)


def checked_blob(path, key):
    if not os.path.lexists(path):
        return False
    info = check_node(path)
    if info.st_mode & stat.S_IWRITE or identity(path) != key:
        raise ValueError(f"Damaged or writable library file: {path}")
    return True


def stage_link(source, dest, info):
    tmp = dest.with_name(".link-" + uuid.uuid4().hex)
    os.link(source, tmp)
    try:
        if not tmp.samefile(source) or not unchanged(dest, info):
            raise ValueError(f"File changed before replacement: {dest}")
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            # Do not clear read-only on a shared link to clean up a failed rename.
            if os.name == "nt":
                empty = tmp.with_suffix(".empty")
                empty.touch(exist_ok=False)
                replace_readonly(empty, tmp)
            tmp.unlink()


def unchanged(path, old):
    now = check_node(path)
    return (os.path.samestat(now, old) and now.st_size == old.st_size and
            now.st_mtime_ns == old.st_mtime_ns and now.st_nlink == old.st_nlink)


def process(home, store, key, rows, operation, prefix, report):
    primary = store / (key + ".jar")
    reserve = store / (key + ".backup")
    restoring = operation == "restore"
    if restoring:
        rows = [x for x in rows if x[1] == prefix]
        if not rows:
            return
    has_backup = checked_blob(reserve, key)
    if has_backup and reserve.stat().st_nlink != 1:
        raise ValueError(f"Recovery copy is not independent: {reserve}")
    if restoring and not has_backup:
        raise ValueError(f"Missing recovery copy for {key}")
    if not restoring:
        has_primary = checked_blob(primary, key)
        if has_backup and has_primary and primary.samefile(reserve):
            raise ValueError("Recovery copy shares the primary file")
    pending = []
    for rel, base, row in rows:
        path = home / rel
        check_path(home, path)
        info = check_node(path)
        if os.path.lexists(primary) and path.samefile(primary):
            if not has_backup:
                raise ValueError("Missing independent copy")
            if restoring:
                checked_copy(reserve, path, key, private_time=int(row["modifiedNs"]))
                report["restored"] += 1
            else:
                report["shared"] += 1
            continue
        if identity(path) != key or not unchanged(path, info):
            raise ValueError(f"Content changed: {path}")
        if restoring:
            continue
        private = store / (hashlib.sha256(base.encode()).hexdigest() + ".private")
        if private.exists() and private.read_text(encoding="utf8") == base and info.st_nlink == 1:
            report["private"] += 1
            continue
        if operation == "verify":
            raise ValueError(f"Expected read-only library link: {path}")
        if not original(path, row, info):
            raise ValueError(f"Not the reviewed original: {path}")
        pending.append((path, info))
    if not pending:
        return
    report["pending"] += len(pending)
    if operation == "preview":
        return
    # Two independently verified physical files must exist before replacing any original.
    if not has_primary:
        checked_copy(pending[0][0], primary, key)
    if not has_backup:
        checked_copy(primary, reserve, key)
    if primary.samefile(reserve) or reserve.stat().st_nlink != 1:
        raise ValueError("Recovery copy is not independent")
    for path, info in pending:
        check_path(home, path)
        stage_link(primary, path, info)
        if not path.samefile(primary):
            raise ValueError(f"Failed link verification: {path}")
        report["linked"] += 1


def run(operation, inventory_path=None, sha256=None, folder=None):
    if operation not in ("preview", "apply", "verify", "restore"):
        raise ValueError("Unknown runtime library operation")
    home = wb.HOME.resolve()
    store = home / ".workbench/runtime-library"
    if operation == "restore":
        if not folder or not folder.startswith(ROOTS) or folder.endswith("/"):
            raise ValueError("Specify the exact server directory relative to workspace")
    elif folder:
        raise ValueError("--folder is only for restore")
    if operation in ("apply", "preview"):
        if not inventory_path or not sha256:
            raise ValueError("Supply the reviewed inventory and its SHA-256")
    wb.DATA.mkdir(exist_ok=True)
    check_node(wb.DATA, True)
    with exclusive(wb.DATA / "runtime-library.lock") as owner:
        if not owner:
            raise RuntimeError("Runtime library is busy")
        if operation == "apply":
            store.mkdir(exist_ok=True)
        if os.path.lexists(store):
            check_node(store, True)
        saved = list(store.glob("*.jsonl.gz"))
        if len(saved) > 1:
            raise ValueError("Ambiguous library snapshot")
        if operation in ("restore", "verify"):
            if not saved:
                raise ValueError("No stored inventory")
            inventory_path = saved[0]
            sha256 = saved[0].name.split(".")[0]
        blob = Path(inventory_path).read_bytes()
        if hashlib.sha256(blob).hexdigest() != sha256:
            raise ValueError("Inventory checksum mismatch")
        snapshot = store / (sha256 + ".jsonl.gz")
        if saved and (saved[0] != snapshot or digest(snapshot) != sha256):
            raise ValueError("Library belongs to another inventory")
        groups = inventory(blob)
        servers = {base for rows in groups.values() for _, base, _ in rows}
        if not groups or (folder and folder not in servers):
            raise ValueError("No matching audited server")
        for server in ([folder] if folder else sorted(servers)):
            check_server(home, server)
        if operation == "apply" and not saved:
            checked_copy(Path(inventory_path), snapshot, sha256)
        if operation == "restore":
            marker = store / (hashlib.sha256(folder.encode()).hexdigest() + ".private")
            if not marker.exists():
                with marker.open("x", encoding="utf8") as out:
                    out.write(folder)
        report = dict(operation=operation, groups=len(groups), servers=len(servers), pending=0, linked=0,
                      restored=0, private=0, shared=0, eligibleBytes=0, inventory=sha256)
        for key, rows in groups.items():
            report["eligibleBytes"] += sum(sorted(r["allocated"] for _, _, r in rows)[2:])
            process(home, store, key, rows, operation, folder, report)
        return report
